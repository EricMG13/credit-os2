"""Acceptance tests for IQ's marked image attachments."""

from base64 import b64decode
from pathlib import Path

import pytest

from deploy_workflow.iq import images


def test_image_kind_is_read_from_the_bytes(tmp_path: Path) -> None:
    for data, mime in (
        (b"\x89PNG\r\n\x1a\n", "image/png"),
        (b"\xff\xd8\xff\xe0", "image/jpeg"),
        (b"GIF89a", "image/gif"),
        (b"GIF87a", "image/gif"),
        (b"RIFF\x04\x00\x00\x00WEBP", "image/webp"),
    ):
        assert images.image_kind(data) == mime
        attachment = images.blob(data, mime)
        assert set(attachment) == {"type", "data", "mimeType"}
        assert attachment["type"] == "blob"
        assert attachment["mimeType"] == mime
        assert b64decode(attachment["data"], validate=True) == data

    path = tmp_path / "x.png"
    path.write_bytes(b"Example P")
    with pytest.raises(images.ImageRefused) as caught:
        images.image_kind(path.read_bytes())
    assert caught.value.code == "not_an_image"
    with pytest.raises(images.ImageRefused) as caught:
        images.image_kind(b"\x00" * 5_242_881)
    assert caught.value.code == "too_large"


def test_image_needs_a_mark_and_a_private_one_raises_the_label() -> None:
    class Mark(str):
        pass

    for mark in (None, "", "internal", "Private", 1, Mark("public"), Mark("private")):
        with pytest.raises(images.ImageRefused) as caught:
            images.label_for_send(mark, "public")
        assert caught.value.code == "unmarked"
    assert images.label_for_send("public", "public") == "public"
    assert images.label_for_send("private", "public") == "private"
    assert images.label_for_send("public", "private") == "private"
