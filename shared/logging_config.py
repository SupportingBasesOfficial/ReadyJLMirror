"""Structured JSON logging setup (ADR-018).

Replace logging.basicConfig() with configure_logging() in api/main.py
and bff/main.py.  LOG_FORMAT=json (default) emits one JSON object per
line; LOG_FORMAT=text emits the classic human-readable format for local
development.

JSON record fields:
  ts        – ISO-8601 UTC timestamp with milliseconds
  level     – DEBUG / INFO / WARNING / ERROR / CRITICAL
  logger    – dotted logger name
  msg       – formatted log message
  exc       – exception traceback (only when record has exc_info)
  + any extra kwargs passed to logger.info(..., extra={...})

No third-party dependencies — pure stdlib only.
"""

from __future__ import annotations

import json
import logging
import datetime

_SKIP_FIELDS: frozenset[str] = frozenset({
    "args", "created", "exc_info", "exc_text", "filename",
    "funcName", "levelname", "levelno", "lineno", "message",
    "module", "msecs", "msg", "name", "pathname", "process",
    "processName", "relativeCreated", "stack_info", "taskName",
    "thread", "threadName",
})


class _JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        ms = f"{int(record.msecs):03d}"
        ts = (
            datetime.datetime.utcfromtimestamp(record.created)
            .strftime("%Y-%m-%dT%H:%M:%S.") + ms + "Z"
        )
        payload: dict = {
            "ts": ts,
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        if record.stack_info:
            payload["stack"] = self.formatStack(record.stack_info)
        for k, v in record.__dict__.items():
            if k in _SKIP_FIELDS or k.startswith("_"):
                continue
            try:
                json.dumps(v)
                payload[k] = v
            except (TypeError, ValueError):
                payload[k] = str(v)
        return json.dumps(payload, ensure_ascii=False)


_TEXT_FORMAT = "%(asctime)s %(levelname)-8s %(name)s  %(message)s"


def configure_logging(level: str = "INFO", fmt: str = "json") -> None:
    """Configure the root logger.  Call once at application startup."""
    handler = logging.StreamHandler()
    if fmt.lower() == "json":
        handler.setFormatter(_JsonFormatter())
    else:
        handler.setFormatter(logging.Formatter(_TEXT_FORMAT))

    root = logging.getLogger()
    root.handlers.clear()
    root.setLevel(level.upper())
    root.addHandler(handler)

    # Prevent uvicorn from installing duplicate handlers when it
    # inherits the root logger; its access/error loggers propagate up.
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        lg = logging.getLogger(name)
        lg.handlers.clear()
        lg.propagate = True
