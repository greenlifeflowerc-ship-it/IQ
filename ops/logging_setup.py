"""Logging setup (BUILD_SPEC §6 reliability): UTF-8-safe console + rotating file.

Arabic text must not crash logging on a Windows cp1252 console, so we reconfigure
stdout/stderr to UTF-8 and attach a UTF-8 ``RotatingFileHandler``.
"""
from __future__ import annotations

import logging
import os
import sys
from logging.handlers import RotatingFileHandler

_FORMAT = "%(asctime)s %(levelname)-7s %(name)s: %(message)s"
_DATEFMT = "%Y-%m-%d %H:%M:%S"


def _force_utf8_streams() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # py3.7+
        except Exception:
            pass


def setup_logging(
    cfg=None,
    *,
    level: str | int = "INFO",
    logs_dir: str = "logs",
    filename: str = "app.log",
    max_bytes: int = 5 * 1024 * 1024,
    backups: int = 5,
) -> logging.Logger:
    """Configure the root logger. Values from ``cfg`` (if given) win over kwargs."""
    if cfg is not None:
        level = cfg.get("logging.level", level)
        logs_dir = cfg.get("paths.logs_dir", logs_dir)
        max_bytes = cfg.get("logging.rotate_max_bytes", max_bytes)
        backups = cfg.get("logging.rotate_backups", backups)

    _force_utf8_streams()
    os.makedirs(logs_dir, exist_ok=True)

    root = logging.getLogger()
    root.setLevel(level if isinstance(level, int) else getattr(logging, str(level).upper(), logging.INFO))

    # Avoid duplicate handlers if called twice (tests, service restarts).
    for h in list(root.handlers):
        root.removeHandler(h)

    fmt = logging.Formatter(_FORMAT, _DATEFMT)

    file_handler = RotatingFileHandler(
        os.path.join(logs_dir, filename), maxBytes=max_bytes,
        backupCount=backups, encoding="utf-8",
    )
    file_handler.setFormatter(fmt)
    root.addHandler(file_handler)

    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(fmt)
    root.addHandler(console)

    # Quiet noisy third-party loggers.
    for noisy in ("httpx", "httpcore", "telegram", "urllib3", "uvicorn.access"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    return root


__all__ = ["setup_logging"]
