"""One loopback HTTP opener for tests: it never goes through HTTP_PROXY.

`urllib.request.urlopen` honours HTTP_PROXY/http_proxy, so a test server on 127.0.0.1 is
unreachable where a proxy is set and NO_PROXY is not. This opener has an empty proxy map and
otherwise behaves as `urlopen` does: the same defaults, the same return value and the same
`urllib.error.HTTPError` raised for an error status.
"""

from __future__ import annotations

import urllib.request
from typing import Any

_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def urlopen(request: urllib.request.Request | str, *args: Any, **kwargs: Any) -> Any:
    """Open `request` as `urllib.request.urlopen` would, without any proxy."""
    return _OPENER.open(request, *args, **kwargs)
