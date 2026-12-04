"""Logging configuration for console and rotating file output."""

from __future__ import annotations

import logging
import logging.handlers
import sys

from gazeopen.paths import logs_dir


def configure_logging(level: int = logging.INFO) -> logging.Logger:
    logger = logging.getLogger("gazeopen")
    logger.setLevel(level)
    if logger.handlers:
        return logger
    formatter = logging.Formatter("%(asctime)s %(levelname)s %(threadName)s %(message)s")
    file_handler = logging.handlers.RotatingFileHandler(logs_dir() / "gazeopen.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)
    if sys.stderr is not None:
        console = logging.StreamHandler(sys.stderr)
        console.setFormatter(formatter)
        logger.addHandler(console)
    return logger
