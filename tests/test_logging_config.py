"""Structured logging."""

from __future__ import annotations

import logging

from zomato_reco.logging_config import (
    ROOT_LOGGER_NAME,
    KeyValueFormatter,
    configure_logging,
    get_logger,
)


def make_record(msg: str, **extra: object) -> logging.LogRecord:
    record = logging.LogRecord("zomato_reco.test", logging.INFO, __file__, 1, msg, None, None)
    for key, value in extra.items():
        setattr(record, key, value)
    return record


def test_formatter_emits_key_value_pairs_with_extras() -> None:
    line = KeyValueFormatter().format(
        make_record("llm_call", model="openai/gpt-oss-120b", tokens=42)
    )
    assert "level=INFO" in line
    assert "logger=zomato_reco.test" in line
    assert "msg=llm_call" in line
    assert "model=openai/gpt-oss-120b" in line
    assert "tokens=42" in line
    assert line.startswith("ts=")


def test_formatter_quotes_values_with_spaces_and_quotes() -> None:
    line = KeyValueFormatter().format(make_record("hello world", note='say "hi"'))
    assert 'msg="hello world"' in line
    assert 'note="say \\"hi\\""' in line


def test_formatter_keeps_multiline_values_on_one_line() -> None:
    line = KeyValueFormatter().format(make_record("a\nb"))
    assert "\n" not in line


def test_configure_logging_is_idempotent() -> None:
    logger = configure_logging("DEBUG")
    configure_logging("WARNING")
    ours = [h for h in logger.handlers if isinstance(h.formatter, KeyValueFormatter)]
    assert len(ours) == 1
    assert logger.level == logging.WARNING


def test_configure_logging_defaults_to_log_level_setting(clean_env) -> None:
    from zomato_reco.config import get_settings

    clean_env.setenv("LOG_LEVEL", "ERROR")
    get_settings.cache_clear()
    try:
        assert configure_logging().level == logging.ERROR
    finally:
        get_settings.cache_clear()


def test_get_logger_is_namespaced() -> None:
    assert get_logger("zomato_reco.core.scoring").name == "zomato_reco.core.scoring"
    assert get_logger("app").name == f"{ROOT_LOGGER_NAME}.app"
    assert get_logger(ROOT_LOGGER_NAME).name == ROOT_LOGGER_NAME
