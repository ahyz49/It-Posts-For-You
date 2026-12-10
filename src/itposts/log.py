"""Logging with secret redaction.

``setup_logging`` writes to logs/itposts.log (rotated, UTF-8). Every record passes through
``redact`` first, which blanks out:
  * any secret registered with ``register_secret`` (the vault registers every token it touches),
  * anything that looks like a Facebook access token (they start with "EAA"),
  * ``access_token=...`` / ``client_secret=...`` / ``fb_exchange_token=...`` values in URLs and form data,
  * invite codes (``ITPOSTS-INVITE-1:...``), which carry the app secret.
Task 9 builds the event stream and notifications on top of this.
"""

from __future__ import annotations

import logging
import re
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path

MASK = "[hidden]"
LOGGER_NAME = "itposts"

_secrets: set[str] = set()
_lock = threading.Lock()
_TOKEN_RE = re.compile(r"\bEAA[A-Za-z0-9]{20,}")
_INVITE_RE = re.compile(r"(ITPOSTS-INVITE-1:)\s*[A-Za-z0-9_\-.]{8,}", re.IGNORECASE)
_PARAM_RE = re.compile(r"((?:access_token|client_secret|fb_exchange_token|input_token)=)[^&\s\"']+")


def register_secret(value: str) -> None:
    if value and len(value) >= 6:  # very short strings would mask ordinary words
        with _lock:
            _secrets.add(value)


def redact(text: str) -> str:
    with _lock:
        known = sorted(_secrets, key=len, reverse=True)
    text = _INVITE_RE.sub(lambda m: m.group(1) + MASK, text)
    for s in known:
        if s in text:
            text = text.replace(s, MASK)
    text = _PARAM_RE.sub(lambda m: m.group(1) + MASK, text)
    return _TOKEN_RE.sub(MASK, text)


class RedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = redact(record.getMessage())
        record.args = None
        if record.exc_info and not record.exc_text:
            record.exc_text = logging.Formatter().formatException(record.exc_info)
        if record.exc_text:
            record.exc_text = redact(record.exc_text)
        return True


def get_logger() -> logging.Logger:
    return logging.getLogger(LOGGER_NAME)


def setup_logging(log_dir: Path, level: int = logging.INFO) -> logging.Logger:
    logger = get_logger()
    logger.setLevel(level)
    for h in list(logger.handlers):  # safe to call twice
        logger.removeHandler(h)
        h.close()
    handler = RotatingFileHandler(
        log_dir / "itposts.log", maxBytes=1_000_000, backupCount=5, encoding="utf-8"
    )
    handler.setFormatter(logging.Formatter("%(asctime)s  %(levelname)-7s %(message)s", "%Y-%m-%d %H:%M:%S"))
    handler.addFilter(RedactingFilter())
    logger.addHandler(handler)
    logger.propagate = False
    return logger
