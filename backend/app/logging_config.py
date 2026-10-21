"""SEC-04: logs carry IDs and event types, never salary data or message text.

The app's own log lines are written that way (for example the ``agent_turn``
event in ``app.agent.orchestrator``). This module is the safety net for
everything that reaches a handler: :class:`RedactingFilter` runs the SEC-08
redactor over every formatted message, and replaces an exception's traceback
with one that keeps the frames (where it failed) but withholds the exception's
message, because a pydantic or database error message can quote the input
values that failed, salary amounts included.
"""

from __future__ import annotations

import logging
import re
import sys
import traceback
from collections.abc import Mapping

from app.agent.redaction import redact

_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"
# Conversation and question IDs are what the logs are correlated by; a UUID's
# hex groups can hold a 9-digit run the ID redactor would otherwise replace.
_UUID = re.compile(r"([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})")
# The loggers uvicorn configures. Their handlers get the filter too, so an
# unhandled exception that uvicorn logs is sanitised the same way.
_EXTERNAL_LOGGERS = ("", "uvicorn", "uvicorn.error", "uvicorn.access")


def safe_exception_text(exc: BaseException) -> str:
    # File, line and function only: a source line can quote literal values.
    frames = "".join(
        f'  File "{frame.filename}", line {frame.lineno}, in {frame.name}\n'
        for frame in traceback.extract_tb(exc.__traceback__)
    )
    chain: list[str] = []
    current: BaseException | None = exc
    while current is not None and len(chain) < 5:
        chain.append(f"{type(current).__module__}.{type(current).__qualname__}")
        current = current.__cause__ or current.__context__
    return (
        "Traceback (most recent call last):\n"
        f"{frames}{' <- '.join(chain)} (message withheld, SEC-04)"
    )


def redact_keeping_ids(text: str) -> str:
    parts = _UUID.split(text)  # odd indexes are the UUIDs themselves
    return "".join(part if i % 2 else redact(part) for i, part in enumerate(parts))


def _redact_arg(value: object) -> object:
    if isinstance(value, str):
        return redact_keeping_ids(value)
    if isinstance(value, bool | int | float):
        return value if redact(str(value)) == str(value) else redact(str(value))
    return redact_keeping_ids(str(value))


def _redacted_args(args: object) -> object:
    if isinstance(args, tuple):
        return tuple(_redact_arg(a) for a in args)
    if isinstance(args, Mapping):
        return {k: _redact_arg(v) for k, v in args.items()}
    return None


class RedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        message = redact_keeping_ids(record.getMessage())
        # Some formatters read the args themselves (uvicorn's access log unpacks
        # client, method, path, version and status), so a record keeps its args,
        # each redacted, whenever they render to the same fully redacted text.
        template = redact_keeping_ids(str(record.msg))
        args = _redacted_args(record.args) if record.args else None
        try:
            keep_args = args is not None and template % args == message
        except (TypeError, ValueError, KeyError):
            keep_args = False
        record.msg, record.args = (template, args) if keep_args else (message, None)  # type: ignore[assignment]
        if record.exc_info is not None and record.exc_info[1] is not None:
            record.exc_text = safe_exception_text(record.exc_info[1])
            record.exc_info = None
        return True


class _CurrentStderrHandler(logging.StreamHandler):  # type: ignore[type-arg]
    """Writes to whatever ``sys.stderr`` is at emit time, so a stream swapped
    after startup (test capture, a reloader) is never written to after it closed."""

    def emit(self, record: logging.LogRecord) -> None:
        self.stream = sys.stderr
        super().emit(record)


def configure_logging(level: str) -> None:
    """Idempotent: called from the app's lifespan, after uvicorn has set up
    its own handlers."""
    redacting = RedactingFilter()

    app_logger = logging.getLogger("app")
    app_logger.setLevel(level)
    if not any(isinstance(h, _CurrentStderrHandler) for h in app_logger.handlers):
        stderr_handler = _CurrentStderrHandler()
        stderr_handler.setFormatter(logging.Formatter(_FORMAT))
        app_logger.addHandler(stderr_handler)

    handlers = [*app_logger.handlers]
    for name in _EXTERNAL_LOGGERS:
        handlers.extend(logging.getLogger(name).handlers)
    for handler in handlers:
        if not any(isinstance(f, RedactingFilter) for f in handler.filters):
            handler.addFilter(redacting)
