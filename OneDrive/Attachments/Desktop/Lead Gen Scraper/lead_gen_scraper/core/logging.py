"""
Logging Configuration - Consistent logging across all components.
"""
import logging
import sys
from typing import Optional
from datetime import datetime


class ColorFormatter(logging.Formatter):
    """Colored formatter for console output."""

    COLORS = {
        'DEBUG': '\033[36m',     # Cyan
        'INFO': '\033[32m',      # Green
        'WARNING': '\033[33m',   # Yellow
        'ERROR': '\033[31m',     # Red
        'CRITICAL': '\033[35m',  # Magenta
    }
    RESET = '\033[0m'

    def format(self, record: logging.LogRecord) -> str:
        # Add color to level name
        color = self.COLORS.get(record.levelname, '')
        record.levelname = f"{color}{record.levelname:8s}{self.RESET}"
        return super().format(record)


def setup_logging(
    level: str = "INFO",
    log_file: Optional[str] = None,
    json_format: bool = False,
) -> None:
    """
    Setup logging configuration.

    Args:
        level: Log level (DEBUG, INFO, WARNING, ERROR, CRITICAL)
        log_file: Optional file path for log output
        json_format: Use JSON format for structured logging
    """
    # Clear existing handlers
    root = logging.getLogger()
    root.handlers.clear()

    # Set level
    root.setLevel(getattr(logging, level.upper(), logging.INFO))

    # Console handler with colors
    console = logging.StreamHandler(sys.stdout)
    console.setLevel(logging.DEBUG)

    if json_format:
        formatter = logging.Formatter(
            '{"time": "%(asctime)s", "level": "%(levelname)s", '
            '"module": "%(name)s", "message": "%(message)s"}'
        )
    else:
        formatter = ColorFormatter(
            '%(asctime)s %(levelname)s [%(name)s] %(message)s',
            datefmt='%H:%M:%S'
        )

    console.setFormatter(formatter)
    root.addHandler(console)

    # File handler (optional)
    if log_file:
        file_handler = logging.FileHandler(log_file)
        file_handler.setLevel(logging.DEBUG)
        file_formatter = logging.Formatter(
            '%(asctime)s %(levelname)s [%(name)s] %(message)s'
        )
        file_handler.setFormatter(file_formatter)
        root.addHandler(file_handler)

    # Suppress noisy loggers
    logging.getLogger('httpx').setLevel(logging.WARNING)
    logging.getLogger('httpcore').setLevel(logging.WARNING)
    logging.getLogger('asyncio').setLevel(logging.WARNING)
    logging.getLogger('apify_client').setLevel(logging.WARNING)


def get_logger(name: str) -> logging.Logger:
    """Get a logger instance for a module."""
    return logging.getLogger(name)


class ProgressLogger:
    """Helper for logging progress of batch operations."""

    def __init__(self, name: str, total: int):
        self.logger = get_logger(name)
        self.total = total
        self.current = 0
        self.start_time = datetime.now()

    def update(self, message: str = "") -> None:
        """Log progress update."""
        self.current += 1
        elapsed = (datetime.now() - self.start_time).total_seconds()
        rate = self.current / elapsed if elapsed > 0 else 0

        self.logger.info(
            f"[{self.current}/{self.total}] {message} "
            f"({rate:.1f}/s, {elapsed:.0f}s elapsed)"
        )

    def complete(self, message: str = "Complete") -> None:
        """Log completion."""
        elapsed = (datetime.now() - self.start_time).total_seconds()
        rate = self.current / elapsed if elapsed > 0 else 0

        self.logger.info(
            f"{message}: {self.current}/{self.total} in {elapsed:.1f}s "
            f"({rate:.1f}/s)"
        )
