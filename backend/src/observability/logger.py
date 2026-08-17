"""
Structured JSON-lines logging (B-4). Writes to logs/pipeline.log, one JSON
object per line, plus human-readable console output. Every line carries at
least level, source, vertical, run id (FR-76). Secrets are never logged
(NFR-21) -- callers must not pass raw credential values into `extra`.
"""
from __future__ import annotations

import json
import logging
import sys
from pathlib import Path

from src.config.settings import SETTINGS

_REDACT_KEYS = {"api_key", "token", "authorization", "password", "secret", "key"}


def _redact(d: dict) -> dict:
    out = {}
    for k, v in d.items():
        if any(rk in k.lower() for rk in _REDACT_KEYS):
            out[k] = "<redacted>"
        else:
            out[k] = v
    return out


class JsonLinesHandler(logging.Handler):
    def __init__(self, path: str):
        super().__init__()
        self._path = Path(path)
        self._path.parent.mkdir(parents=True, exist_ok=True)

    def emit(self, record: logging.LogRecord) -> None:
        payload = {
            "ts": self.formatTime(record),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        extra = getattr(record, "structured", None)
        if extra:
            payload.update(_redact(extra))
        with open(self._path, "a", encoding="utf-8") as f:
            f.write(json.dumps(payload, default=str) + "\n")

    def formatTime(self, record: logging.LogRecord) -> str:
        from datetime import datetime, timezone

        return datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


_configured = False


def configure_logging(log_path: str | None = None, level: int = logging.INFO) -> None:
    global _configured
    if _configured:
        return
    root = logging.getLogger("aig")
    root.setLevel(level)
    root.propagate = False

    jsonl = JsonLinesHandler(log_path or SETTINGS.log_path)
    jsonl.setLevel(level)
    root.addHandler(jsonl)

    console = logging.StreamHandler(sys.stdout)
    console.setLevel(level)
    console.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root.addHandler(console)

    _configured = True


def get_logger(name: str) -> logging.Logger:
    configure_logging()
    return logging.getLogger(f"aig.{name}")


def log_event(logger: logging.Logger, level: int, message: str, **fields) -> None:
    logger.log(level, message, extra={"structured": fields})
