"""SEC-04: the redacting log filter and its exception sanitising."""

from __future__ import annotations

import io
import logging
from collections.abc import Iterator

import pytest

from app.logging_config import RedactingFilter, configure_logging


@pytest.fixture
def captured() -> Iterator[tuple[logging.Logger, io.StringIO]]:
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
    handler.addFilter(RedactingFilter())
    logger = logging.getLogger("tests.sec04")
    logger.addHandler(handler)
    logger.setLevel(logging.DEBUG)
    logger.propagate = False
    try:
        yield logger, stream
    finally:
        logger.removeHandler(handler)


def test_identifiers_in_a_formatted_message_are_redacted(
    captured: tuple[logging.Logger, io.StringIO],
) -> None:
    logger, stream = captured
    logger.warning("contact %s or %s, id %s", "noa@example.com", "052-1234567", "123456789")

    output = stream.getvalue()
    assert "noa@example.com" not in output
    assert "052-1234567" not in output
    assert "123456789" not in output
    assert "[אימייל הוסר]" in output


def test_conversation_ids_survive_redaction(
    captured: tuple[logging.Logger, io.StringIO],
) -> None:
    # Found in the live latency run: this UUID's last group holds a 9-digit run.
    conversation_id = "3f2a9c1e-7b4d-4e8a-9c0f-a123456789bc"
    logger, stream = captured
    logger.info("agent_turn conversation=%s id=%s", conversation_id, "123456789")

    output = stream.getvalue()
    assert f"conversation={conversation_id}" in output
    assert "id=[מספר מזהה הוסר]" in output


def test_an_exception_keeps_its_type_and_frames_but_not_its_message(
    captured: tuple[logging.Logger, io.StringIO],
) -> None:
    logger, stream = captured
    try:
        try:
            raise KeyError("base_salary")
        except KeyError as inner:
            raise ValueError("base_salary=18500 is invalid") from inner
    except ValueError:
        logger.exception("unhandled_error path=/api/conversations")

    output = stream.getvalue()
    assert "unhandled_error path=/api/conversations" in output
    assert "builtins.ValueError <- builtins.KeyError" in output
    assert "test_logging_config.py" in output  # the frame that raised
    assert "18500" not in output
    assert "message withheld" in output


def test_configure_logging_is_idempotent() -> None:
    configure_logging("INFO")
    configure_logging("INFO")

    app_logger = logging.getLogger("app")
    own_handlers = [h for h in app_logger.handlers if type(h).__name__ == "_CurrentStderrHandler"]
    assert len(own_handlers) == 1
    assert sum(isinstance(f, RedactingFilter) for f in own_handlers[0].filters) == 1
    assert app_logger.level == logging.INFO
