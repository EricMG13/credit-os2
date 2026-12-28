"""Account store and HTTPS settings for the live office service."""

from __future__ import annotations

import re
from collections.abc import Mapping
from urllib.parse import urlsplit

ACCOUNTS_DIR_ENV = "CREDIT_OS_ACCOUNTS_DIR"
PUBLIC_ORIGIN_ENV = "CREDIT_OS_HTTPS_ORIGIN"


def configured_https_origin(environ: Mapping[str, str]) -> str | None:
    """Read the dedicated HTTPS hostname used by the office's proxy."""
    origin = environ.get(PUBLIC_ORIGIN_ENV)
    if origin is None:
        return None
    try:
        parsed = urlsplit(origin)
    except ValueError as error:
        raise ValueError(f"{PUBLIC_ORIGIN_ENV} must be a dedicated HTTPS hostname") from error
    hostname = parsed.hostname or ""
    if not (
        len(hostname) <= 253
        and hostname != "localhost"
        and not hostname.endswith(".localhost")
        and re.fullmatch(
            r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?",
            hostname,
        )
        and parsed.netloc == hostname
        and origin == f"https://{hostname}"
    ):
        raise ValueError(f"{PUBLIC_ORIGIN_ENV} must be a dedicated HTTPS hostname")
    return origin
