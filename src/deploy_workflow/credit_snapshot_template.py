"""The Credit Snapshot template's fixed text. At this stage it holds only the placeholder words.

A placeholder (CS-R11) is a word shown in grey italic inside an analyst cell that no formula in the
workbook reads, naming what goes there. It is never stored as data: the `Sources` sheet lists the
cell as kind `analyst` with empty text. An analyst cell a formula reads stays empty and is left out
of this table.
"""

from __future__ import annotations

# (block, column) of an analyst cell -> the word it shows.
PLACEHOLDERS: dict[tuple[str, str], str] = {
    ("New issue", "Guidance"): "bps",
    ("New issue", "OID"): "px",
    ("New issue", "Commit date"): "date",
    ("New issue", "Covenant score"): "score",
}
