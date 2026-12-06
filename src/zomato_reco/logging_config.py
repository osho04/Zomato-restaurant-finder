"""Structured key=value logging (docs/architecture.md section 8.4).

Usage::

    from zomato_reco.logging_config import configure_logging, get_logger

    configure_logging("INFO")
    log = get_logger(__name__)
    log.info("llm_call", extra={"model": "openai/gpt-oss-120b", "latency_ms": 812})

Output::

    ts=2026-12-03T21:14:05 level=INFO logger=zomato_reco msg=llm_call
        model=openai/gpt-oss-120b latency_ms=812      (one line in practice)
"""

from __future__ import annotations

import logging
import sys
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime

ROOT_LOGGER_NAME = "zomato_reco"

# Fields of the request being handled, if any. A ContextVar keeps concurrent requests apart.
_REQUEST: ContextVar[dict[str, object] | None] = ContextVar("zomato_reco_request", default=None)

# Attributes every LogRecord has; anything else on the record came from `extra=`.
_STANDARD_ATTRS = frozenset(
    vars(logging.LogRecord("", 0, "", 0, "", None, None)).keys() | {"message", "asctime"}
)

_HANDLER_MARKER = "_zomato_reco_handler"


def _format_value(value: object) -> str:
    text = str(value)
    if text == "" or any(ch in text for ch in ' "=\n\t'):
        escaped = text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
        return f'"{escaped}"'
    return text


class KeyValueFormatter(logging.Formatter):
    """Formats records as ``key=value`` pairs, appending any ``extra=`` fields."""

    def format(self, record: logging.LogRecord) -> str:
        pairs: list[tuple[str, object]] = [
            ("ts", datetime.fromtimestamp(record.created).isoformat(timespec="seconds")),
            ("level", record.levelname),
            ("logger", record.name),
            ("msg", record.getMessage()),
        ]
        pairs.extend(
            (key, value)
            for key, value in record.__dict__.items()
            if key not in _STANDARD_ATTRS and not key.startswith("_")
        )
        request = _REQUEST.get()
        if request is not None and "request_id" not in record.__dict__:
            pairs.append(("request_id", request["request_id"]))
        line = " ".join(f"{key}={_format_value(value)}" for key, value in pairs)
        if record.exc_info:
            line += "\n" + self.formatException(record.exc_info)
        return line


@contextmanager
def request_context() -> Iterator[dict[str, object]]:
    """Collect the fields of one request's summary log line.

    Yields a dict that already holds a new ``request_id``. While the block runs, code anywhere
    below can add to it with :func:`add_request_fields`, and every line formatted by
    :class:`KeyValueFormatter` carries the ``request_id``.
    """
    fields: dict[str, object] = {"request_id": uuid.uuid4().hex[:8]}
    token = _REQUEST.set(fields)
    try:
        yield fields
    finally:
        _REQUEST.reset(token)


def add_request_fields(**fields: object) -> None:
    """Add fields to the current request's summary line. Does nothing outside a request."""
    request = _REQUEST.get()
    if request is not None:
        request.update(fields)


def configure_logging(level: str | None = None) -> logging.Logger:
    """Configure the package logger. Safe to call more than once (no duplicate handlers).

    ``level`` defaults to the ``LOG_LEVEL`` setting. Entry points (CLI, Streamlit app, scripts)
    call ``configure_logging()`` once at startup.
    """
    if level is None:
        from zomato_reco.config import get_settings

        level = get_settings().log_level
    logger = logging.getLogger(ROOT_LOGGER_NAME)
    logger.setLevel(level.upper())
    if not any(getattr(h, _HANDLER_MARKER, False) for h in logger.handlers):
        handler = logging.StreamHandler(sys.stderr)
        handler.setFormatter(KeyValueFormatter())
        setattr(handler, _HANDLER_MARKER, True)
        logger.addHandler(handler)
    logger.propagate = False
    return logger


def get_logger(name: str) -> logging.Logger:
    """Return a logger under the package namespace, e.g. ``get_logger(__name__)``."""
    if name != ROOT_LOGGER_NAME and not name.startswith(ROOT_LOGGER_NAME + "."):
        name = f"{ROOT_LOGGER_NAME}.{name}"
    return logging.getLogger(name)
