"""ENGINE-Q-014: a UTF-16 or NUL-bearing CSV is refused, not read as Windows-1252 garbage."""

import pytest

from deploy_vii.inputs.csv_text import CsvDecodeError, decode_csv_text


@pytest.mark.parametrize(
    "raw",
    [
        "A,B\n1,2\n".encode("utf-16"),
        b"\xfe\xff" + "A,B\n".encode("utf-16-be"),
        b"A,B\x00\n1,2\n",
    ],
)
def test_utf16_or_nul_bytes_are_refused(raw: bytes) -> None:
    with pytest.raises(CsvDecodeError):
        decode_csv_text(raw)


def test_utf8_and_cp1252_still_decode() -> None:
    assert decode_csv_text("Name\nété\n".encode()) == "Name\nété\n"
    assert decode_csv_text(b"Name\n\xe9t\xe9\n") == "Name\nété\n"
