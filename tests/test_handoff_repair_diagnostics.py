"""Repair decisions use the public refusal text and the draft alone."""

import re
from time import perf_counter

import pytest

from deploy_workflow import handoff_delivery as hd
from deploy_workflow.model.handoff import ModuleTools, _where
from deploy_workflow.model.redact import REPLACEMENT, Redactor
from deploy_workflow.prose_checks import lost_values, redact_diagnostic_text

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


def _diagnostic(line: int, row: str, column: int) -> str:
    rows = ["|a|b|", "|---|---|", "|1|2|"]
    if line == 0:
        rows[2] = "|1|2|3|"
    rows[line] = row
    with pytest.raises(ValueError) as error:
        hd.table(list(enumerate(rows, 1)))
    message = str(error.value)
    assert hd.table_faults("\n".join(rows)) == (message,)
    assert f"col {column} " in message
    assert not re.search(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]", message)
    snippets = re.findall(r'\("(.*?)"\)', message)
    assert snippets and all(len(part) <= 80 for part in snippets)
    assert "|" in snippets[-1]
    return message


def _assert_redacted(message: str, prefix: str) -> None:
    assert prefix not in message
    assert "A" * 6 not in message
    assert REPLACEMENT in message


@pytest.mark.parametrize("prefix", ["ghp_", "sk-", "github_pat_"])
@pytest.mark.parametrize("line", [0, 2], ids=["header", "body"])
@pytest.mark.parametrize("length", [36, 120])
@pytest.mark.parametrize("mode", ["split", "intact", "escaped"])
def test_credential_diagnostics(prefix: str, line: int, length: int, mode: str) -> None:
    payload = "A" * length
    if mode == "intact":
        row = "|x|y|" + prefix + payload + "|"
    elif mode == "escaped":
        row = "|x|y|" + prefix + payload[:10] + r"\|" + payload[10:] + "|"
    else:
        row = "|x|" + prefix + payload[:10] + "|" + payload[10:] + "|"
    column = 9 if line == 0 else row.index("|", 3) + 1
    message = _diagnostic(line, row, column)
    _assert_redacted(message, prefix)
    if mode == "split":
        assert REPLACEMENT + "|" + REPLACEMENT in message


@pytest.mark.parametrize("prefix", ["ghp_", "sk-", "github_pat_"])
@pytest.mark.parametrize("line,padding", [(0, 60), (2, 50)])
def test_long_split_credential(prefix: str, line: int, padding: int) -> None:
    left = "|" + "p" * padding + "|" + prefix + "A" * 60
    row = left + "|" + "A" * 60 + "|"
    message = _diagnostic(line, row, 9 if line == 0 else len(left) + 1)
    _assert_redacted(message, prefix)
    assert REPLACEMENT + "|" in message


@pytest.mark.parametrize(
    "row,marker",
    [
        ("   |x|ghp_" + "A" * 10 + "|" + "A" * 26 + "|", "[redacted]|[redacted]"),
        (
            "|x|ghp_|" + "A" * 10 + "|" + "A" * 10 + "|" + "A" * 16 + "|",
            "[redacted]|[redacted]|[redacted]|[redacted]",
        ),
        ("|x|ghp_" + "A" * 10 + "|||" + "A" * 26 + "|", "[redacted]|||[redacted]"),
        ("|x|gh|p_" + "A" * 36 + "|", "[redacted]|[redacted]"),
        ("|x|tvly-prod-" + "A" * 6 + "|" + "A" * 6 + "|", "[redacted]|[redacted]"),
        ("|x|\x00ghp_" + "A" * 10 + "|" + "A" * 26 + "\x07|", r"\x00[redacted]|[redacted]\x07"),
        (
            "|ghp_" + "A" * 10 + "|" + "A" * 26 + "|sk-" + "B" * 10 + "|" + "B" * 10 + "|",
            "[redacted]|[redacted]|[redacted]|[redacted]",
        ),
    ],
)
def test_unusual_credential_splits(row: str, marker: str) -> None:
    message = _diagnostic(2, row, row.index("|", row.index("|", row.index("|") + 1) + 1) + 1)
    _assert_redacted(message, "ghp_")
    assert "tvly-" not in message and "sk-" not in message and "B" * 6 not in message
    assert marker in message


def test_separator_and_header_boundary_redaction() -> None:
    row = "|---|ghp_" + "A" * 10 + "|" + "A" * 26 + "|"
    _assert_redacted(_diagnostic(1, row, 20), "ghp_")
    message = hd.header_fault(1, row, hd.table_cells(1, row), ["---", "---"])
    _assert_redacted(message, "ghp_")
    assert "col 20 " in message
    assert message.count(REPLACEMENT + "|" + REPLACEMENT) == 2


@pytest.mark.parametrize(
    "row",
    [
        "| ASIA | 1250 | 3400 | 5600 | 7800 |",
        "| sk- | -5 | x |",
        "| EBITDA | 120 | 98765 |",
        "| $1,250.5m | 5.2x | 123456789012 |",
        "| FY2024 | 2024-09-30 | 3.1% |",
        r"| IFRS \| Adj | 120 | 98765 |",
        "| AR24 p.12 | 120 | 98765 |",
        "| Note A | Note B | 120 |",
        "| Risk | -12345678901234567890 | extra |",
        "|%2|0sk-" + "A" * 20 + "|extra|",
        "| sk | -12345678901234567890 | extra |",
    ],
)
def test_financial_diagnostics_preserved(row: str) -> None:
    message = _diagnostic(2, row, 15 if "ASIA" in row else row.rindex("|", 0, -1) + 1)
    assert REPLACEMENT not in message
    assert row.replace("\\", r"\\") in message
    if "98765" in row:
        new = "|a|b|\n|---|---|\n|1|2|"
        old = new.rsplit("\n", 1)[0] + "\n" + row
        assert any(loss["value"] == "98765" for loss in lost_values(old, new, (message,)))


@pytest.mark.parametrize("neighbor", ["EBITDA", "98765"])
def test_spaced_credential_neighbor(neighbor: str) -> None:
    row = "| x | ghp_" + "A" * 36 + " | " + neighbor + " |"
    message = _diagnostic(2, row, row.rindex("|", 0, -1) + 1)
    _assert_redacted(message, "ghp_")
    assert neighbor in message


@pytest.mark.parametrize(
    "credential",
    [
        "eyJhbGciOiJIUzI1NiJ9.e30.demoSignature",
        "PASSWORD=demo,Token12345",
        "AWS_SECRET_ACCESS_KEY=secretvalue123",
        "SECRET_KEY=secretvalue123",
        '"password": "supersecret"',
        "Bearer demoToken12345",
        "https://user:secretpass@example.com/path",
        "API_KEY=secretvalue123",
        "TOKEN: mysecret123",
        'PASSWORD="supersecret"',
        "SECRET=abc12345",
        "AKIA" + "ABCDEFGHIJKLMNOP",
        "ASIA" + "ABCDEFGHIJKLMNOP",
        "eyJabcdefgh.eyJabcdef",
        "eyJabcdefgh.eyJabcdef.signature",
        "-----BEGIN " + "PRIVATE KEY-----",
        "-----BEGIN RSA " + "PRIVATE KEY-----",
        "-----BEGIN OPENSSH " + "KEY-----",
    ],
)
def test_diagnostic_families(credential: str) -> None:
    (message,) = hd.table_faults(f"|a|b|\n|---|---|\n|x|{credential}|z|")
    assert REPLACEMENT in message
    assert credential not in message
    sensitive = "secretpass" if credential.startswith("https://") else credential
    assert all(sensitive[i : i + 6] not in message for i in range(len(sensitive) - 5))


@pytest.mark.parametrize(
    "token",
    [
        "ghp_" + "A" * 36,
        "sk-" + "B" * 20,
        "AKIA" + "ABCDEFGHIJKLMNOP",
        "Bearer demoToken12345",
    ],
)
def test_padded_splits(token: str) -> None:
    for cut in range(1, len(token)):
        row = f"| x | {token[:cut]} | {token[cut:]} |"
        (message,) = hd.table_faults(f"|a|b|\n|---|---|\n{row}")
        assert message.count(REPLACEMENT) == 2, cut
        assert all(token[i : i + 6] not in message for i in range(len(token) - 5)), cut


def test_jwt_prefix_run() -> None:
    text = "|a|b|\n|---|---|\n|x|" + "eyJ" * 20_000 + "|z|"
    start = perf_counter()
    hd.table_faults(text)
    assert perf_counter() - start < 1.0


@pytest.mark.parametrize("first", ["ghp_" + "A" * 36 + "|12345", " sk | -5 "])
def test_filtered_neighbor_split(first: str) -> None:
    row = f"|{first}|ghp_BBBB|{'B' * 32}|"
    (message,) = hd.table_faults(f"|a|b|\n|---|---|\n{row}")
    assert "BBBBBB" not in message
    assert "ghp_BBBB" not in message


@pytest.mark.parametrize(
    "token",
    [
        "sk-" + "B" * 36,
        "sk-" + "B" * 48,
        "sk-proj-" + "B" * 36,
        "sk-ant-api03-" + "B" * 36,
        "github_pat_" + "B" * 36,
        "tvly-" + "B" * 24,
    ],
)
def test_open_ended_splits(token: str) -> None:
    leaks = []
    for cut in range(1, len(token)):
        row = f"| {token[:cut]} | {token[cut:]} | 98765 |"
        messages = [
            _diagnostic(line, row, 9 if line == 0 else row.rindex("|", 0, -1) + 1)
            for line in range(3)
        ]
        loss = next(item for item in lost_values(row, "") if item["value"] == "98765")
        messages.append(str(loss["context"]))
        if any(
            message.count(REPLACEMENT) < 2 or "BBBBBB" in message for message in messages
        ) or f"({REPLACEMENT}, line" not in _where(loss):
            leaks.append(cut)
    assert not leaks


def test_final_redactor(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Redactor, "text", lambda self, value: value + " checked")
    assert (
        hd._redact_row("TOKEN=secretvalue /home/analyst/report")
        == "[redacted] <home>/report checked"
    )


def test_overlapping_access_keys() -> None:
    (message,) = hd.table_faults(
        "|a|b|\n|---|---|\n|AKIA" + "ABCDEFGH|AKIA" + "QRSTUVWXYZ234567|x|"
    )
    assert "[redacted]|[redacted]|x|" in message


def test_loss_feedback_redacts_context() -> None:
    key = "ghp_" + "A" * 36
    before = f"|{key}|98765|x|\n|---|---|"
    (dropped,) = lost_values(before, "")
    assert dropped["value"] == "98765"
    assert dropped["context"] == "|[redacted]|98765|x|"


def test_rejection_redacts_legacy_context() -> None:
    key = "ghp_" + "A" * 36
    before = f"|{key}|98765|x|\n|---|---|"
    tools = Draft(before)
    tools.rejected = [(before, [])]
    tools.events = None
    tools.accepted = False
    dropped = tools._record_dropped_values("", {})
    assert dropped
    assert dropped[0]["context"] == "|[redacted]|98765|x|"
    dropped[0]["context"] = before.splitlines()[0]
    assert key not in _where(dropped[0])
    feedback = tools._finalize_write("", ["repair"], dropped, "")
    assert "98765" in feedback and key not in feedback


@pytest.mark.parametrize("comment,column", [("<!--t-->", 13), ("<!--|t|-->", 15)])
def test_inline_comment_column(comment: str, column: int) -> None:
    (message,) = hd.table_faults(f"|a|b|\n|---|---|\n|x{comment}|y|z|")
    assert f"col {column} " in message


def test_separator_location() -> None:
    (message,) = hd.table_faults("|a|b|\n|---|---|---|")
    assert "in the separator row at col" in message


@pytest.mark.parametrize(
    "first",
    [
        "sk-" + "B" * 20,
        "sk-proj-" + "B" * 20,
        "sk-ant-" + "B" * 10,
        "github_pat_" + "B" * 22,
        "tvly-" + "B" * 12,
        "ghp_" + "Q" * 28,
        "AKIA23456723",
        "ASIA23456723",
    ],
)
def test_numeric_tail(first: str) -> None:
    row = f"| {first} | 23456723 |"
    if first.startswith(("AKIA", "ASIA")):
        row += " 98765 |"
    header = hd.header_fault(1, row, hd.table_cells(1, row), ["---"])
    separator = hd.table_faults(f"|a|b|\n{row}\n|1|2|")[0]
    body = hd.table_faults(f"|a|b|\n|---|---|\n{row} x |")[0]
    for message in (header, separator, body):
        assert first not in message and "23456723" not in message


def test_pat_cut_40() -> None:
    row = f"| github_pat_{'B' * 29} | BBBBBBB | 98765 |"
    assert "BBBBBBB" not in redact_diagnostic_text(row)


@pytest.mark.parametrize(
    "row,expected",
    [
        (f"| ghp_{'Q' * 28} | 23456723 |", []),
        (f"| github_pat_{'B' * 22} | 23456723 |", []),
        (f"| sk-{'B' * 20} | 23456723 |", []),
        (f"| sk-proj-{'B' * 20} | 23456723 |", []),
        (f"| sk-ant-{'B' * 10} | 23456723 |", []),
        (f"| tvly-{'B' * 12} | 23456723 |", []),
        ("| AKIA23456723 | 23456723 | 98765 |", ["98765"]),
        (f"|ghp_{'A' * 36}|98765|x|", ["98765"]),
        (f"| ghp_{'A' * 36} | 98765 | x |", ["98765"]),
    ],
)
def test_masked_loss(row: str, expected: list[str]) -> None:
    tools = Draft(row)
    tools.rejected = [(row, [])]
    tools.events = None
    tools.accepted = False
    dropped = tools._record_dropped_values("", {})
    assert dropped == lost_values(row, "")
    assert dropped is not None
    feedback = tools._finalize_write("", ["repair"], dropped, "")
    assert "23456723" not in feedback
    for loss in dropped:
        assert "23456723" not in _where(loss)
        assert REPLACEMENT in str(loss["context"])
    assert [loss["value"] for loss in dropped] == expected


@pytest.mark.parametrize(
    "assignment",
    [
        "PASSWORD: `hunter2`",
        'TOKEN="abc',
        "PASSWORD=p@ss'word123",
        "PASSWORD=demo,Token12345",
        "AWS_SECRET_ACCESS_KEY=secret123",
        '"password": "supersecret"',
    ],
)
def test_assignment_cell(assignment: str) -> None:
    assert redact_diagnostic_text(f"| Revenue | 98765 | {assignment} |") == (
        "| Revenue | 98765 | [redacted] |"
    )


def test_assignment_boundary() -> None:
    assert redact_diagnostic_text("| Revenue | 98765 | TOKEN=abc |") == (
        "| Revenue | 98765 | [redacted] |"
    )


def test_jwt_boundary() -> None:
    row = "| Auth | eyJhbGciOiJIUzI1NiJ9.eyJzdWIi | OiIxMjM0NTY3ODkwIn0.c2lnbmF0dXJl |"
    assert "c2lnbmF0" not in redact_diagnostic_text(row)


@pytest.mark.parametrize(
    "row", [("|sk-" + "A" * 20 + "|1") * 2300, "| sk | -5 " * 2300, "|eyJaaaa" * 20_000]
)
def test_boundary_run(row: str) -> None:
    start = perf_counter()
    redact_diagnostic_text(row + "|")
    assert perf_counter() - start < 1.0


@pytest.mark.parametrize("unit", ["|sk-" + "A" * 20 + "|1", "| sk | -5 "])
def test_probe_work(unit: str, monkeypatch: pytest.MonkeyPatch) -> None:
    from deploy_workflow import prose_checks

    original = prose_checks._match_key_at
    scanned = 0

    def measure(text: str, start: int, pattern: re.Pattern[str]) -> int | None:
        nonlocal scanned
        end = original(text, start, pattern)
        scanned += (end or start) - start
        return end

    monkeypatch.setattr(prose_checks, "_match_key_at", measure)
    row = unit * 2300 + "|"
    redact_diagnostic_text(row)
    assert scanned <= len(row)


@pytest.mark.parametrize(
    ("label", "figure"),
    [
        ("Bearer shares", "98765"),
        ("Risk bearer", "98765"),
        ("risk-weighted-assets-ratio", "98765"),
        ("Bearer shares", "12,345"),
    ],
)
def test_fable_m1(label: str, figure: str) -> None:
    assert [loss["value"] for loss in lost_values(f"| {label} | {figure} |", "")] == [figure]


@pytest.mark.parametrize(
    ("assignment", "expected"),
    [
        ("TOKEN= | hunter2", "[redacted]|[redacted]"),
        (r"PASSWORD=ab\|cd", "[redacted]"),
        ('TOKEN="ab|cd"', "[redacted]|[redacted]"),
        (r"https://user:pa\|ss@host", "[redacted]host"),
        ('TOKEN="abc def', "[redacted]"),
    ],
)
def test_astra_h1_fable_l1(assignment: str, expected: str) -> None:
    assert redact_diagnostic_text(f"| x | {assignment} |").rstrip(" |") == f"| x | {expected}"


def test_astra_h2() -> None:
    region = "| ASIA | 1250 | 3400 | 5600 | 7800 |"
    assert redact_diagnostic_text(region) == region
    row = "| ASIA | 23456723 | 23456723 | 98765 |"
    assert redact_diagnostic_text(row) == "| [redacted]|[redacted]|[redacted] | 98765 |"
    test_masked_loss(row, ["98765"])


_OPEN_KEYS = [
    "sk-" + "A" * 20,
    "sk-proj-" + "A" * 20,
    "sk-ant-" + "A" * 10,
    "github_pat_" + "A" * 22,
    "tvly-" + "A" * 12,
]


@pytest.mark.parametrize("key", _OPEN_KEYS)
def test_astra_m1(key: str) -> None:
    test_masked_loss(f"| {key} || 23456723 |", [])


@pytest.mark.parametrize("key", [*_OPEN_KEYS, "ghp_" + "Q" * 28, "AKIA23456723"])
def test_astra_m2(key: str) -> None:
    test_masked_loss(f"| {key} | 23456723 | 98765 | x |", ["98765"])
