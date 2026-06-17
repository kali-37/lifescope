"""Logging configuration for LifeScope.

Uses the stdlib ``logging`` module with a Rich handler for pretty console output
and a rotating file handler so the daemon's log never grows unbounded.
"""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

from rich.logging import RichHandler

_CONFIGURED = False


def configure_logging(level: str = "INFO", *, log_path: Path | None = None) -> logging.Logger:
    """Configure root logging once and return the LifeScope logger.

    Console output is colourised via Rich; a rotating file handler keeps a
    persistent record at ``log_path`` (capped at ~5 files of 1 MiB each).
    """
    global _CONFIGURED
    logger = logging.getLogger("lifescope")
    if _CONFIGURED:
        return logger

    logger.setLevel(level)
    logger.propagate = False

    console_handler = RichHandler(
        rich_tracebacks=True,
        show_path=False,
        markup=True,
        log_time_format="[%H:%M:%S]",
    )
    console_handler.setLevel(level)
    logger.addHandler(console_handler)

    if log_path is not None:
        try:
            log_path.parent.mkdir(parents=True, exist_ok=True)
            file_handler = RotatingFileHandler(
                log_path, maxBytes=1_048_576, backupCount=5, encoding="utf-8"
            )
            file_handler.setLevel(level)
            file_handler.setFormatter(
                logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s")
            )
            logger.addHandler(file_handler)
        except OSError:
            # Never let logging setup take the daemon down.
            logger.warning("Could not open log file at %s; continuing console-only.", log_path)

    _CONFIGURED = True
    return logger


def get_logger(name: str = "lifescope") -> logging.Logger:
    """Return a child logger under the configured ``lifescope`` root."""
    return logging.getLogger(name if name.startswith("lifescope") else f"lifescope.{name}")
