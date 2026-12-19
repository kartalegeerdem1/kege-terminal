"""Gizli değerleri maskeleyen log yapılandırması."""
from __future__ import annotations

import logging
import re

_PATTERNS = [
    re.compile(r"(bot)(\d{6,}:[A-Za-z0-9_-]{20,})"),  # Telegram token in URLs
    re.compile(r"(\b\d{6,}:[A-Za-z0-9_-]{30,}\b)"),
    re.compile(r"((?:password|token|secret|private_key|cookie)[\"']?\s*[:=]\s*[\"']?)([^\s\"',]+)", re.I),
]


def redact(text: str) -> str:
    for p in _PATTERNS:
        if p.groups == 2:
            text = p.sub(lambda m: m.group(1) + "***", text)
        else:
            text = p.sub("***", text)
    return text


class RedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            msg = record.getMessage()
        except Exception:
            return True
        red = redact(msg)
        if red != msg:
            record.msg = red
            record.args = ()
        return True


def setup_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    handler.addFilter(RedactingFilter())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level)
    # httpx logs full URLs (incl. bot token) at INFO — keep it at WARNING
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
