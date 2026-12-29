"""Repair decisions use the public refusal text and the draft alone."""

import re

import pytest

from deploy_workflow import handoff_delivery as hd
from deploy_workflow.model.handoff import ModuleTools
from deploy_workflow.model.redact import Redactor
from deploy_workflow.prose_checks import lost_values

HEADER = "| A | B | C | D | E | F | G | H | Notes |"
SEP = "|" + "---|" * 9
SHORT = r"| 1 | 2 | 3 | 4 | 5 | 6 | a\|b | source |"
EXTRA = SHORT + " left | right |"
VALID = SHORT + r" left \| right |"


def refusal(separator: str, row: str) -> str:
    lines = [HEADER, separator, row]
    with pytest.raises(ValueError) as error:
        hd.table(list(enumerate(lines, 1)))
    message = str(error.value)
    assert hd.table_faults("\n".join(lines)) == (message,)
    return message


def test_row_boundaries() -> None:
    prefix = "Markdown table row does not match its header at line 3: the row has "
    extra = refusal(SEP, EXTRA)
    assert extra.startswith(prefix + "10 cells and the header has 9")
    assert f"col {EXTRA.index('| right') + 1} " in extra
    assert r"a\\|b | source | left | right" in extra
    short = refusal(SEP, SHORT)
    assert short.startswith(prefix + "8 cells and the header has 9")
    assert f"col {len(SHORT)} " in short
    assert short.endswith('source |")')
    assert hd.row_fault(3, ["x"] * 8, ["h"] * 9) == prefix + "8 cells and the header has 9"
    assert hd.table_cells(3, VALID)[-3:] == ["a|b", "source", "left | right"]


@pytest.mark.parametrize("count", [8, 10])
def test_separator_boundaries(count: int) -> None:
    separator = "|" + "---|" * count
    message = refusal(separator, VALID)
    assert message.startswith(
        f"Invalid Markdown table header at line 1: the header has 9 cells and "
        f'the separator row has {count} ("{HEADER}")'
    )
    assert f"col {min(len(separator), len(SEP))} " in message


def test_blank_split_hint() -> None:
    (message,) = hd.table_faults(f"{HEADER}\n{VALID}")
    assert "the second row is not made of --- cells" in message
    assert message.endswith(hd.BLANK_SPLITS)


def test_escaped_previews() -> None:
    controls = '\\"\t\x00\x1b\x7f\x85\x9f\u2028\u2029'
    escaped = r"\\\"\t\x00\x1b\x7f\x85\x9f\u2028\u2029"
    pad = "\u2028" * 2000
    row = SHORT + pad + controls + "|right" + pad + "|"
    message = refusal(SEP, row)
    assert len(message) <= 300
    assert f"col {row.index('|right') + 1} " in message
    assert escaped + "|right" in message
    head = f"|{controls}\n\r|{pad}|"
    header = hd.header_fault(1, head, ["A", "B"], ["---"])
    assert len(header) <= 340
    assert escaped + r"\n\r|" in header
    assert f"col {head.index('|', 1) + 1} " in header
    for fault in (message, header):
        assert not re.search(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]", fault)
        for snippet in re.findall(r'\("(.*?)"\)', fault):
            assert len(snippet) <= 80
            assert snippet.endswith("...")
            assert not snippet.endswith(("\\...", "\\u...", "\\u2...", "\\u20...", "\\u202..."))


class Draft(ModuleTools):
    def __init__(self, text: str) -> None:
        self.draft = text.encode()
        self.strip_markers = False
        self.writes = 0

    def write_handoff(self, markdown: str) -> str:
        self.writes += 1
        self.draft = markdown.encode()
        return "OK"

    def replace(self, old: str, new: str) -> str:
        return self.edit_handoff([{"old": old, "new": new}])


@pytest.mark.parametrize(
    ("old", "reason"),
    [
        ("missing", "not found (0 matches)"),
        ("twice", "matches 2 times"),
        ("triple", "matches 3 times"),
    ],
)
def test_match_counts(old: str, reason: str) -> None:
    draft = Draft("twice twice triple triple triple")
    before = draft.draft
    assert draft.replace(old, "x").startswith(f"ERROR: edit 1: old text {reason}")
    assert draft.draft == before and draft.writes == 0


@pytest.mark.parametrize(
    ("first", "second", "reason"),
    [
        ("changed", "unique", "not found (0 matches)"),
        ("changed", "dup", "matches 2 times"),
        ("dup", "dup", "matches 3 times"),
        ("changed", "", "old must be nonempty"),
    ],
)
def test_atomic_rollback(first: str, second: str, reason: str) -> None:
    draft = Draft("unique\r\ndup dup é")
    before = draft.draft
    error = draft.edit_handoff([{"old": "unique", "new": first}, {"old": second, "new": "X"}])
    assert error.startswith("ERROR: edit 2:") and reason in error
    assert draft.draft == before and draft.writes == 0


def test_net_noop() -> None:
    draft = Draft("A")
    assert draft.edit_handoff([{"old": "A", "new": "B"}, {"old": "B", "new": "A"}]) == (
        "ERROR: edits change nothing"
    )
    assert draft.draft == b"A" and draft.writes == 0


def test_fixed_repair_sequence() -> None:
    status = "Status: Pending review"
    rating = "Rating: BBB+ (Stable)"
    sections = "\n".join(f"## Section {i}\n{status}" for i in range(1, 4))
    draft = Draft(f"{HEADER}\n{SEP}\n{EXTRA}\n\n{sections}\n\n## Rating\n{rating}")
    (fault,) = hd.table_faults(draft.draft.decode())
    position = re.search(r"col (\d+)", fault)
    assert position
    index = int(position[1]) - 1
    patched = EXTRA[:index] + "\\" + EXTRA[index:]
    assert draft.replace(EXTRA, patched) == "OK"
    assert patched == VALID and not hd.table_faults(draft.draft.decode())

    failures = []
    for target, replacement in [
        (status, "Status: Verified"),
        (rating.replace("Stable", "stable"), "Rating: A- (Stable)"),
    ]:
        error = draft.replace(target, replacement)
        failures.append(error)
        if "matches 3 times" in error:
            target = "## Section 2\n" + target
            replacement = "## Section 2\n" + replacement
        elif "0 matches" in error:
            target = rating
        result = draft.replace(target, replacement)
        if result != "OK":
            failures.append(result)
    assert len(failures) == 2 and draft.writes == 3
    assert "matches 3 times" in failures[0] and "0 matches" in failures[1]
    expected = sections.replace("## Section 2\n" + status, "## Section 2\nStatus: Verified")
    assert (
        draft.draft
        == f"{HEADER}\n{SEP}\n{VALID}\n\n{expected}\n\n## Rating\nRating: A- (Stable)".encode()
    )


@pytest.mark.parametrize("line", [0, 2])
def test_table_preview_does_not_excuse_lost_value(line: int) -> None:
    rows = ["|x|y|", "|---|---|", "|a|b|"]
    new = "\n".join(rows)
    rows[line] += "98765|"
    old = "\n".join(rows)
    faults = hd.table_faults(old)
    assert "98765" in faults[0]
    assert any(loss["value"] == "98765" for loss in lost_values(old, new, faults))


@pytest.mark.parametrize("prefix", ["ghp_", "sk-"])
@pytest.mark.parametrize("padding", [1, 50])
@pytest.mark.parametrize("line", [0, 2])
def test_table_preview_redacts_before_clipping(prefix: str, padding: int, line: int) -> None:
    key = prefix + "A" * 36
    rows = ["|x|y|", "|---|---|", "|a|b|"]
    rows[line] = "|" + "a" * padding + "|b|" + key + "|"
    issue = hd.table_faults("\n".join(rows))[0]
    assert prefix not in issue
    assert key not in issue
    assert Redactor().text(issue) == issue


@pytest.mark.parametrize("indent", [1, 2, 3])
@pytest.mark.parametrize(
    ("line", "row", "column"), [(2, "|a|b|c|", 5), (2, "|a|", 3), (1, "|---|---|---|", 9)]
)
def test_physical_column(indent: int, line: int, row: str, column: int) -> None:
    rows = ["|x|y|", "|---|---|", "|a|b|"]
    rows[line] = " " * indent + row
    with pytest.raises(ValueError) as error:
        hd.table(list(enumerate(rows, 1)))
    issue = str(error.value)
    assert hd.table_faults("\n".join(rows)) == (issue,)
    assert f"col {column + indent} " in issue
