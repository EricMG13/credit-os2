"""Identify marked image bytes and format SDK blob attachments."""

from base64 import b64encode
from typing import Literal

from deploy_workflow.iq.outbound import Label

MAX_IMAGE = 5 * 1024 * 1024

_SIGNATURES = {
    b"\x89PNG\r\n\x1a\n": "image/png",
    b"\xff\xd8\xff": "image/jpeg",
    b"GIF87a": "image/gif",
    b"GIF89a": "image/gif",
}


class ImageRefused(ValueError):
    def __init__(self, code: Literal["unmarked", "not_an_image", "too_large"]) -> None:
        super().__init__(code)
        self.code = code


def image_kind(data: bytes) -> str:
    if type(data) is not bytes:
        raise ImageRefused("not_an_image")
    if len(data) > MAX_IMAGE:
        raise ImageRefused("too_large")
    for signature, kind in _SIGNATURES.items():
        if data.startswith(signature):
            return kind
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return "image/webp"
    raise ImageRefused("not_an_image")


def label_for_send(mark: object, session_label: Label) -> Label:
    if type(mark) is not str or mark not in ("public", "private"):
        raise ImageRefused("unmarked")
    if type(session_label) is not str or session_label not in ("public", "private"):
        raise ImageRefused("unmarked")
    return "private" if "private" in (mark, session_label) else "public"


def blob(data: bytes, kind: str) -> dict[str, str]:
    if type(kind) is not str or kind != image_kind(data):
        raise ImageRefused("not_an_image")
    return {"type": "blob", "data": b64encode(data).decode("ascii"), "mimeType": kind}
