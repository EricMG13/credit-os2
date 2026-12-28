"""P13-Q14: the web fetch guards of docs/rulings/2026-11-13-cpdr-web-lookup.md, offline.

Expected values are literal: at most 3 redirects, a redirect without Location refused, a body one
byte over the cap refused (never truncated, even in chunks), every resolved address public.
"""

from collections.abc import Callable

import pytest

from deploy_workflow.research import webfetch

HOST = "www.fca.org.uk"
Answer = tuple[int, dict[str, str], bytes]


class Response:
    def __init__(self, answer: Answer, chunk: int) -> None:
        self.status, self._h, self._body = answer
        self._chunk, self._pos = chunk, 0

    def getheader(self, name: str, /) -> str | None:
        return self._h.get(name)

    def read(self, amt: int) -> bytes:
        part = self._body[self._pos : self._pos + min(amt, self._chunk)]
        self._pos += len(part)
        return part


class Connection:
    def __init__(self, handler: Callable[[str], Answer], chunk: int) -> None:
        self.handler, self.chunk, self.path = handler, chunk, ""

    def request(self, method: str, url: str, *, headers: dict[str, str]) -> None:
        self.path = url

    def getresponse(self) -> Response:
        return Response(self.handler(self.path), self.chunk)

    def close(self) -> None:
        pass


def run(
    handler: Callable[[str], Answer],
    *,
    chunk: int = 10**9,
    addresses: tuple[str, ...] = ("93.184.216.34",),
) -> tuple[webfetch.FetchRecord, bytes | None]:
    record, body, _ = webfetch.fetch(
        f"https://{HOST}/0",
        manifest_hosts=frozenset({HOST}),
        resolver=lambda host: list(addresses),
        connect=lambda target: Connection(handler, chunk),
        cap=100,
        clock=lambda: 0.0,
    )
    return record, body


def chain(hops: int) -> Callable[[str], Answer]:
    """/0 redirects to /1 ... /hops, which answers 200."""

    def handler(path: str) -> Answer:
        n = int(path[1:])
        if n < hops:
            return 302, {"Location": f"https://{HOST}/{n + 1}"}, b""
        return 200, {"Content-Type": "text/plain"}, b"done"

    return handler


def test_three_redirects_are_followed_a_fourth_is_refused() -> None:
    record, body = run(chain(3))
    assert (record.reason, body) == (None, b"done")
    record, body = run(chain(4))
    assert body is None
    assert record.reason is not None
    assert "redirected more than 3 times" in record.reason


def test_redirect_without_location_is_refused() -> None:
    seen: list[str] = []

    def handler(path: str) -> Answer:
        seen.append(path)
        assert len(seen) < 6, "a redirect without Location was followed again"
        return 302, {}, b""

    record, body = run(handler)
    assert body is None
    assert record.reason is not None
    assert "redirected without a location" in record.reason
    assert seen == ["/0"]


@pytest.mark.parametrize("chunk", [10**9, 100, 7])
def test_body_over_the_cap_is_refused_whatever_the_chunking(chunk: int) -> None:
    record, body = run(lambda path: (200, {}, b"a" * 101), chunk=chunk)
    assert body is None
    assert record.reason is not None
    assert "larger than the 100-byte cap" in record.reason


@pytest.mark.parametrize("chunk", [10**9, 100, 7])
def test_body_exactly_at_the_cap_is_kept_whole(chunk: int) -> None:
    record, body = run(lambda path: (200, {}, b"a" * 100), chunk=chunk)
    assert (record.reason, body) == (None, b"a" * 100)


@pytest.mark.parametrize(
    "addresses", [("93.184.216.34", "10.0.0.1"), ("10.0.0.1", "93.184.216.34")]
)
def test_any_non_public_resolved_address_refuses_the_host(addresses: tuple[str, ...]) -> None:
    seen: list[str] = []

    def handler(path: str) -> Answer:
        seen.append(path)
        return 200, {}, b"x"

    record, body = run(handler, addresses=addresses)
    assert body is None
    assert seen == []
    assert record.reason is not None
    assert "10.0.0.1, which is not a public address" in record.reason
