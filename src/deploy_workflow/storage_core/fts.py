"""Convert user text to literal FTS5 terms for the unicode61 indexes."""

import re
import unicodedata
from typing import Final

MAX_FTS5_QUERY_CHARS: Final = 512
_TERMS = re.compile(r"[^\W_]+")


def sanitize_fts5_query(query: str) -> str:
    """Return quoted terms joined by implicit AND, or an empty string to skip MATCH."""
    if "\x00" in query:
        raise ValueError("search query contains a NUL byte")
    if len(query) > MAX_FTS5_QUERY_CHARS:
        raise ValueError("search query exceeds maximum length")
    return " ".join(f'"{term}"' for term in _TERMS.findall(unicodedata.normalize("NFC", query)))
