"""Dispatch IQ and Research Notes requests through their existing HTTP handlers."""

from __future__ import annotations

from typing import TYPE_CHECKING
from urllib.parse import SplitResult

from . import iq as iq_routes
from . import iq_1b, iq_chat, iq_chat_v2

if TYPE_CHECKING:
    from . import _AppRoutes, _SignalReplies


def _iq_1b_request(handler: _SignalReplies, url: SplitResult, routes: _AppRoutes) -> None:
    if iq_1b.is_1b_path(url.path):
        reply = iq_1b.reply(handler, url, routes.iq_1b, handler.account)
        if reply is not None:
            raise reply


def _iq_chat_any_request(handler: _SignalReplies, url: SplitResult, routes: _AppRoutes) -> None:
    _iq_chat_v2_request(handler, url, routes)
    _iq_chat_request(handler, url, routes)


def _iq_chat_v2_request(handler: _SignalReplies, url: SplitResult, routes: _AppRoutes) -> None:
    if iq_chat_v2.is_v2_path(url.path):
        reply = iq_chat_v2.reply(handler, url, routes.iq_chat_v2, handler.account)
        if reply is not None:
            raise reply


def _iq_chat_request(handler: _SignalReplies, url: SplitResult, routes: _AppRoutes) -> None:
    if iq_chat.is_chat_path(url.path):
        reply = iq_chat.reply(handler, url, routes.iq_chat, handler.account)
        if reply is not None:
            raise reply


def _iq_request(handler: _SignalReplies, url: SplitResult, routes: _AppRoutes) -> None:
    if url.path.startswith(iq_routes.PREFIX + "/"):
        reply = iq_routes.reply(handler, url, routes.iq, handler.account)
        if reply is not None:
            raise reply
