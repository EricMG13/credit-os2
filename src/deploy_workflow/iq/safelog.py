"""Log an IQ error's type and stack positions without its data."""

import logging
import traceback


class _Detached(Exception):
    pass


def error_frames(logger: logging.Logger, where: str, error: BaseException) -> None:
    """Log a fixed operation name and stack positions, without exception text."""
    frames = ", ".join(
        f"{frame.filename}:{frame.lineno} in {frame.name}"
        for frame in traceback.extract_tb(error.__traceback__)
    )
    # Keep handleError's fallback diagnostic from reaching the caller's exception.
    try:
        raise _Detached from None
    except _Detached:
        logger.error("%s: %s [%s]", where, type(error).__name__, frames)
