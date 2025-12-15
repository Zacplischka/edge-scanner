"""Logging configuration for Edge Scanner."""

from __future__ import annotations

import logging
import os
from datetime import datetime
from pathlib import Path
from typing import Optional

LOG_DIR = Path("data/logs")
LOG_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
DATE_FORMAT = "%Y-%m-%d %H:%M:%S"

# Log levels for different components
DEFAULT_LOG_LEVEL = "INFO"
DEBUG_LOG_LEVEL = "DEBUG"


def setup_logging(
    level: str = DEFAULT_LOG_LEVEL,
    log_to_file: bool = True,
    log_to_console: Optional[bool] = None
) -> logging.Logger:
    """
    Configure logging for the application.

    Args:
        level: Log level (DEBUG, INFO, WARNING, ERROR, CRITICAL)
        log_to_file: Whether to write logs to file
        log_to_console: Whether to write logs to console (defaults to DEBUG env var)

    Returns:
        Configured logger instance
    """
    # Create logger
    logger = logging.getLogger("edge_scanner")

    # Avoid duplicate handlers on multiple calls
    if logger.handlers:
        return logger

    logger.setLevel(getattr(logging, level.upper(), logging.INFO))
    logger.propagate = False  # Prevent duplicate logs to root logger

    # File handler
    if log_to_file:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        log_file = LOG_DIR / f"scanner_{datetime.now():%Y%m%d}.log"
        file_handler = logging.FileHandler(log_file, encoding="utf-8")
        file_handler.setLevel(logging.DEBUG)  # Capture all levels to file
        file_handler.setFormatter(logging.Formatter(LOG_FORMAT, DATE_FORMAT))
        logger.addHandler(file_handler)

    # Console handler (for development)
    if log_to_console is None:
        log_to_console = os.getenv("DEBUG", "").lower() in ("1", "true", "yes")

    if log_to_console:
        console_handler = logging.StreamHandler()
        console_handler.setLevel(logging.DEBUG)
        console_handler.setFormatter(logging.Formatter(LOG_FORMAT, DATE_FORMAT))
        logger.addHandler(console_handler)

    return logger


def get_logger(name: str) -> logging.Logger:
    """
    Get a child logger for a specific module/component.

    Args:
        name: Component name (e.g., "scanner", "api", "persistence")

    Returns:
        Child logger instance
    """
    return logging.getLogger(f"edge_scanner.{name}")


def log_api_call(
    logger: logging.Logger,
    endpoint: str,
    sport: str,
    response_time_ms: float,
    status_code: int,
    quota_remaining: Optional[int] = None,
    quota_used: Optional[int] = None
) -> None:
    """
    Log an API call with relevant metrics.

    Args:
        logger: Logger instance
        endpoint: API endpoint called
        sport: Sport key
        response_time_ms: Response time in milliseconds
        status_code: HTTP status code
        quota_remaining: API quota remaining (if available)
        quota_used: API calls used (if available)
    """
    quota_info = ""
    if quota_remaining is not None:
        quota_info = f" | quota_remaining={quota_remaining}"
    if quota_used is not None:
        quota_info += f" | quota_used={quota_used}"

    logger.info(
        f"API call | endpoint={endpoint} | sport={sport} | "
        f"status={status_code} | time_ms={response_time_ms:.0f}{quota_info}"
    )


def log_scan_start(
    logger: logging.Logger,
    sports: list,
    regions: list,
    scan_types: list,
    stake: float,
    sharp_book: Optional[str] = None
) -> None:
    """Log the start of a scan operation."""
    logger.info(
        f"Scan started | sports={len(sports)} | regions={regions} | "
        f"types={scan_types} | stake={stake} | sharp_book={sharp_book}"
    )


def log_scan_complete(
    logger: logging.Logger,
    arb_count: int,
    ev_count: int,
    middle_count: int,
    duration_ms: float,
    api_calls: int
) -> None:
    """Log scan completion with summary statistics."""
    logger.info(
        f"Scan complete | arbs={arb_count} | ev={ev_count} | middles={middle_count} | "
        f"duration_ms={duration_ms:.0f} | api_calls={api_calls}"
    )


def log_opportunity_found(
    logger: logging.Logger,
    opp_type: str,
    sport: str,
    event: str,
    edge_or_roi: float,
    books: tuple,
    suspicious: bool = False
) -> None:
    """Log when an opportunity is found."""
    level = logging.WARNING if suspicious else logging.INFO
    suspicious_flag = " [SUSPICIOUS]" if suspicious else ""
    logger.log(
        level,
        f"Opportunity found{suspicious_flag} | type={opp_type} | sport={sport} | "
        f"event={event} | value={edge_or_roi:.2f}% | books={books}"
    )


def log_warning(
    logger: logging.Logger,
    warning_type: str,
    message: str,
    **context
) -> None:
    """Log a warning with context."""
    context_str = " | ".join(f"{k}={v}" for k, v in context.items())
    logger.warning(f"{warning_type} | {message} | {context_str}")


def log_error(
    logger: logging.Logger,
    error_type: str,
    message: str,
    exception: Optional[Exception] = None,
    **context
) -> None:
    """Log an error with context and optional exception."""
    context_str = " | ".join(f"{k}={v}" for k, v in context.items())
    if exception:
        logger.error(f"{error_type} | {message} | {context_str}", exc_info=exception)
    else:
        logger.error(f"{error_type} | {message} | {context_str}")
