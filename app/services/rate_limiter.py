"""Thread-safe in-memory sliding-window rate limiter for single-server Flask.

Protects authentication, complaint submission, and support endpoints against
brute-force logins and spam without requiring an external Redis instance.
"""

import threading
import time
from collections import defaultdict, deque
from flask import current_app

_lock = threading.Lock()
_buckets: dict[str, deque[float]] = defaultdict(deque)


def check_rate_limit(key: str, *, limit: int, window_seconds: int) -> tuple[bool, int]:
    """Check and record an attempt for `key`.

    Returns `(allowed, retry_after_seconds)`.
    When `RATE_LIMIT_ENABLED` is False (e.g., default pytest config), always allows.
    """
    if not current_app.config.get("RATE_LIMIT_ENABLED", True):
        return True, 0

    now = time.monotonic()
    cutoff = now - window_seconds

    with _lock:
        dq = _buckets[key]
        while dq and dq[0] <= cutoff:
            dq.popleft()
        if len(dq) >= limit:
            retry_after = max(1, int(dq[0] + window_seconds - now))
            return False, retry_after
        dq.append(now)
        return True, 0


def reset_rate_limits() -> None:
    """Clear all buckets (used by automated tests)."""
    with _lock:
        _buckets.clear()
