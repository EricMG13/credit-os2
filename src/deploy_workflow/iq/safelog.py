"""Log an IQ error's type and stack positions without its data."""

import logging
import traceback


def error_frames(logger: logging.Logger, where: str, error: BaseException) -> None:
    """Log a fixed operation name and stack positions, without exception text."""
    frames = ", ".join(
        f"{frame.filename}:{frame.lineno} in {frame.name}"
        for frame in traceback.extract_tb(error.__traceback__)
    )
    logger.error("%s: %s [%s]", where, type(error).__name__, frames)
