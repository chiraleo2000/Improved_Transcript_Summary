"""Structured logging bootstrap. Supports plain-text and single-line JSON."""
from __future__ import annotations

import json
import logging
import sys
from logging.config import dictConfig

from app.core.config import settings


class JsonFormatter(logging.Formatter):
    """Minimal JSON log formatter — no external dependency."""

    def format(self, record: logging.LogRecord) -> str:  # noqa: D401
        payload = {
            "ts":      self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level":   record.levelname,
            "logger":  record.name,
            "msg":     record.getMessage(),
        }
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        rid = getattr(record, "request_id", None)
        if rid:
            payload["request_id"] = rid
        return json.dumps(payload, ensure_ascii=False)


def setup_logging(level: str = "INFO") -> None:
    use_json = bool(getattr(settings, "log_json", False))
    formatter_key = "json" if use_json else "default"
    dictConfig({
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": {
            "default": {
                "format": "%(asctime)s %(levelname)-5s [%(name)s] %(message)s",
            },
            "json": {
                "()": "app.core.logging.JsonFormatter",
            },
        },
        "handlers": {
            "stdout": {
                "class": "logging.StreamHandler",
                "stream": sys.stdout,
                "formatter": formatter_key,
                "level": level,
            },
        },
        "root": {"handlers": ["stdout"], "level": level},
        "loggers": {
            "uvicorn.error":  {"level": level},
            "uvicorn.access": {"level": "WARNING"},
            "sqlalchemy.engine": {"level": "WARNING"},
        },
    })
    logging.getLogger(__name__).info(
        "Logging initialized (json=%s)", use_json,
    )

