"""Shared inline HTML comment scanning for retained Markdown readers."""

import re

_CODE_SPAN = re.compile(r"(`+).+?\1")


def open_comment_scan(line: str) -> tuple[str, int | None]:
    """Return text outside complete comments and the column in `line` of the `<!--` left open,
    else None. The one scan behind `inline_comments`."""
    kept = ""
    offset = 0
    while True:
        masked = _CODE_SPAN.sub(lambda match: "x" * len(match[0]), line)
        opener = masked.find("<!--")
        if opener < 0:
            return kept + line, None
        if masked.startswith(">", opener + 4):
            end = opener + 5
        elif masked.startswith("->", opener + 4):
            end = opener + 6
        elif (closer := masked.find("-->", opener + 4)) >= 0:
            end = closer + 3
        else:
            return kept + line[:opener], offset + opener
        kept, line, offset = kept + line[:opener], line[end:], offset + end


def inline_comments(line: str) -> tuple[str, bool]:
    """Return text outside complete comments and whether a comment remains open."""
    kept, column = open_comment_scan(line)
    return kept, column is not None
