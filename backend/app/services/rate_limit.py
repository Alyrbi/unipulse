"""A small in-memory sliding-window rate limiter.

Enough for a single-process first release (login and AI endpoints). A
multi-server deployment would move this to Redis (deferred, see
docs/requirements-status.md).
"""

import threading
import time
from collections import defaultdict, deque


class RateLimiter:
    """Allow at most ``limit`` hits per ``window`` seconds for each key."""

    def __init__(self, limit: int, window: float = 60.0) -> None:
        self.limit = limit
        self.window = window
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def hit(self, key: str) -> bool:
        """Record a hit; return ``False`` if the key is over its limit."""
        now = time.monotonic()
        with self._lock:
            hits = self._hits[key]
            while hits and now - hits[0] > self.window:
                hits.popleft()
            if len(hits) >= self.limit:
                return False
            hits.append(now)
            return True

    def reset(self) -> None:
        """Forget every key (used by tests)."""
        with self._lock:
            self._hits.clear()
