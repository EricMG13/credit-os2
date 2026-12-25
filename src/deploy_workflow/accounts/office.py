"""Account store and HTTPS settings for the live office service."""

from __future__ import annotations

import re
from collections.abc import Mapping
from ipaddress import IPv4Address
from urllib.parse import SplitResult, urlsplit

ACCOUNTS_DIR_ENV = "CREDIT_OS_ACCOUNTS_DIR"
PUBLIC_ORIGIN_ENV = "CREDIT_OS_HTTPS_ORIGIN"


def _valid_ipv4_origin(origin: str, parsed: SplitResult) -> bool:
    try:
        address = IPv4Address(parsed.hostname or "")
        port = parsed.port
    except ValueError:
        return False
    authority = str(address) if port is None else f"{address}:{port}"
    return (
        origin == f"https://{authority}"
        and port not in (0, 443)
        and not address.is_loopback
        and not address.is_unspecified
        and not address.is_multicast
        and not address.is_link_local
        and not address.is_reserved
    )


def configured_https_origin(environ: Mapping[str, str]) -> str | None:
    """Read the dedicated HTTPS origin used by the office's proxy."""
    origin = environ.get(PUBLIC_ORIGIN_ENV)
    if origin is None:
        return None
    message = f"{PUBLIC_ORIGIN_ENV} must be a dedicated HTTPS hostname or IPv4 address"
    try:
        parsed = urlsplit(origin)
    except ValueError:
        raise ValueError(message) from None
    hostname = parsed.hostname or ""
    valid_dns_origin = (
        len(hostname) <= 253
        and hostname != "localhost"
        and not hostname.endswith(".localhost")
        and re.fullmatch(
            r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?",
            hostname,
        )
        and parsed.netloc == hostname
        and origin == f"https://{hostname}"
    )
    if valid_dns_origin or _valid_ipv4_origin(origin, parsed):
        return origin
    raise ValueError(message)
