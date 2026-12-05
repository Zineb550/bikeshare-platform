"""Logging in one shared key=value format.

Every service logs to stdout (for `docker compose logs`) and to
`logs/<service>.log` (shipped to Loki by Promtail). Each line carries
`level=` and `service=` so Loki can filter on them without parsing the
message.
"""
from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path


class KeyValueFormatter(logging.Formatter):
    """Format records as `ts=... level=... service=... logger=... msg="..."`."""

    def __init__(self, service: str) -> None:
        super().__init__()
        self.service = service

    def format(self, record: logging.LogRecord) -> str:
        message = record.getMessage()
        if record.exc_info:
            message = f"{message} | {self.formatException(record.exc_info)}"
        message = message.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " | ")
        ts = self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z")
        return (
            f'ts={ts} level={record.levelname} service={self.service} '
            f'logger={record.name} msg="{message}"'
        )


def setup_logging(service: str, log_dir: Path, level: int = logging.INFO) -> logging.Logger:
    """Configure the root logger once per process and return the service logger."""
    log_dir.mkdir(parents=True, exist_ok=True)
    formatter = KeyValueFormatter(service)

    root = logging.getLogger()
    root.setLevel(level)
    for handler in list(root.handlers):
        root.removeHandler(handler)

    stream = logging.StreamHandler(sys.stdout)
    stream.setFormatter(formatter)
    root.addHandler(stream)

    # Rotation keeps a long-running demo from filling the disk.
    file_handler = RotatingFileHandler(
        log_dir / f"{service}.log", maxBytes=20_000_000, backupCount=3, encoding="utf-8"
    )
    file_handler.setFormatter(formatter)
    root.addHandler(file_handler)

    # Third-party libraries are noisy at INFO.
    for noisy in ("urllib3", "google", "botocore"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    return logging.getLogger(service)
