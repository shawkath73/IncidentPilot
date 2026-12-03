"""Retry transient provider errors (rate limits, overload) with exponential backoff."""

from __future__ import annotations

import time
from collections.abc import Callable

TRANSIENT_CODES = {429, 500, 502, 503, 504}
TRANSIENT_WORDS = ("RESOURCE_EXHAUSTED", "UNAVAILABLE", "DEADLINE_EXCEEDED")


def is_transient(exc: Exception) -> bool:
    code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    if isinstance(code, int):
        return code in TRANSIENT_CODES
    return any(word in str(exc) for word in TRANSIENT_WORDS)


def call_with_retries[T](fn: Callable[[], T], *, attempts: int = 4, base_delay: float = 5.0,
                      sleep: Callable[[float], None] = time.sleep) -> T:
    """Call fn(); on a transient error wait base_delay, 2x, 4x... and try again."""
    for attempt in range(1, attempts + 1):
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001 - only transient errors are retried
            if attempt == attempts or not is_transient(exc):
                raise
            sleep(base_delay * 2 ** (attempt - 1))
    raise RuntimeError("unreachable")
