"""E-DL-01: the artifacts listing publishes each file's SHA-256 from the delivery record."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from react_frontend import artifacts

DIGEST = "c" * 64


def _delivery(root: Path, listed: dict[str, str | None], files: dict[str, bytes]) -> dict:
    folder = root / "one" / "deliveries" / DIGEST
    folder.mkdir(parents=True)
    for name, data in files.items():
        (folder / name).write_bytes(data)
    receipt = {"files": {k: v for k, v in listed.items() if v is not None}}
    (folder / "delivery.json").write_text(json.dumps(receipt))
    return {
        "evidence": {
            "downloads": [{"href": f"../runs/one/deliveries/{DIGEST}/{name}"} for name in files]
        }
    }


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def test_listing_carries_the_hash_the_delivery_record_publishes(tmp_path: Path) -> None:
    html, calc = b"<html>model</html>", b'{"a":1}\r\n'
    record = _delivery(
        tmp_path,
        {"model.html": _sha(html), "calculation.json": None},
        {"model.html": html, "calculation.json": calc},
    )
    available = artifacts.artifacts(record, tmp_path, "one")
    rows = {row["label"]: row for row in artifacts.entries(available, "one")}
    assert rows["HTML Model"]["sha256"] == _sha(html)
    assert "sha256" not in rows["Calculation JSON"]


def test_a_recorded_hash_that_is_not_the_served_bytes_is_not_published(tmp_path: Path) -> None:
    record = _delivery(tmp_path, {"model.html": "0" * 64}, {"model.html": b"served"})
    rows = artifacts.entries(artifacts.artifacts(record, tmp_path, "one"), "one")
    assert "sha256" not in rows[0]
