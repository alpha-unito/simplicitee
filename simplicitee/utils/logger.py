"""Simple reusable logger for simplicitee.

Provides a get_logger(name) function that returns a configured
logging.Logger. Handlers are added only once per logger name.

Usage:
    from simplicitee.utils import get_logger
    log = get_logger(__name__)
    log.info("hello")
"""
from __future__ import annotations

import logging
from logging import Logger
from typing import Optional

_DEFAULT_LOG_FORMAT = "%(asctime)s %(levelname)-8s %(message)s"
_DEFAULT_DATEFMT = "%Y-%m-%d %H:%M:%S"


def _ensure_handler(logger: Logger, level: int) -> None:
    # Only add handlers once to avoid duplicate logs on repeated imports
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter(_DEFAULT_LOG_FORMAT, _DEFAULT_DATEFMT))
        handler.setLevel(level)
        logger.addHandler(handler)


def get_logger(name: str = "simplicitee", level: Optional[int] = None) -> Logger:
    """Return a configured logger instance.

    - name: logger name (usually __name__ from callers)
    - level: optional logging level (e.g., logging.DEBUG).

    If level is not provided, the logger will inherit the root logging
    level or default to INFO.
    """
    logger = logging.getLogger(name)
    if level is None:
        # Use existing level if set, otherwise default to INFO
        level = logger.level if logger.level != 0 else logging.INFO
    logger.setLevel(level)
    _ensure_handler(logger, level)
    return logger


def set_log_level(level: int) -> None:
    """Set the logging level for the simplicitee root logger and all
    currently configured simplicitee loggers.
    """
    root = logging.getLogger("simplicitee")
    root.setLevel(level)
    for name, logger in logging.root.manager.loggerDict.items():
        if isinstance(logger, logging.Logger) and name.startswith("simplicitee"):
            logger.setLevel(level)
            _ensure_handler(logger, level)
