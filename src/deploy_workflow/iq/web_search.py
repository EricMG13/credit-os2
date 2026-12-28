"""Authorise and record an IQ web search before invoking the host engine."""

import logging
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal

from deploy_workflow.iq import gates, outbound, safelog
from deploy_workflow.iq.outbound import Policy, Turn
from deploy_workflow.iq.signal_carry import ToolResult
from deploy_workflow.research import weblookup, websearch

SEARCH_COUNT = 8
Engine = Callable[[str, int], websearch.SearchOutcome | weblookup.Refused]
_LOG = logging.getLogger(__name__)


def engine(runtime: weblookup.Runtime, today: date) -> Engine:
    client = websearch.WebSearchClient(runtime, today, follow_redirects=False)

    def search(query: str, count: int) -> websearch.SearchOutcome | weblookup.Refused:
        try:
            query.encode("utf-8")
        except UnicodeEncodeError:
            return weblookup.Refused("search query must be valid UTF-8")
        return client.search(query, count=count)

    return search


@dataclass(frozen=True)
class Search:
    engine: Engine
    policy: Policy


class SearchRefused(Exception):
    def __init__(self, code: Literal["engine_refused", "engine_failed"]) -> None:
        super().__init__(code)
        self.code = code


def handle(
    search: Search, db: sqlite3.Connection, turn: Turn, arguments: object, *, now: datetime
) -> ToolResult:
    gates.require("web_search")
    query = outbound.query_of("web_search", arguments)
    if query is None:
        raise outbound.OutboundRefused("bad_ask")
    outbound.authorise(db, turn, query, now=now, policy=search.policy)
    if query.text is None:
        raise outbound.OutboundRefused("bad_ask")

    code: Literal["engine_refused", "engine_failed"] = "engine_refused"
    try:
        outcome = search.engine(query.text, SEARCH_COUNT)
        if isinstance(outcome, websearch.SearchOutcome):
            return ToolResult("public", websearch.format_search_frame(outcome), (), "host")
        if not isinstance(outcome, weblookup.Refused):
            raise TypeError("unexpected search outcome")
    except Exception as error:  # noqa: BLE001 -- fail closed: may hold query, logged
        # An engine or framing failure can contain the query or request URL.
        safelog.error_frames(_LOG, "web search", error)
        code = "engine_failed"
    raise SearchRefused(code) from None
