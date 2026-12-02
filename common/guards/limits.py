"""Limits that stop runaway use: a rate limit per client, a daily cap on model calls, a call budget per run.

All in memory and per process. That is enough for one server; behind several instances use the platform's own
limiter as well. They fail closed: over the limit means refused (or, for the model cap, answered without the model),
never "let it through".
"""
from __future__ import annotations

import os
import threading
import time
from collections import defaultdict, deque


def env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, "") or default)
    except ValueError:
        return default


class RateLimiter:
    """At most `limit` events per `window` seconds for each key (a client address)."""

    def __init__(self, limit: int, window: float = 60.0, clock=time.monotonic):
        self.limit, self.window, self._clock = limit, window, clock
        self._hits: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def retry_after(self, key: str) -> int:
        """0 if the event is allowed (and counted); otherwise the seconds to wait."""
        if self.limit <= 0:
            return 0
        now = self._clock()
        with self._lock:
            q = self._hits[key]
            while q and now - q[0] >= self.window:
                q.popleft()
            if len(q) >= self.limit:
                return max(1, int(self.window - (now - q[0])) + 1)
            q.append(now)
            if len(self._hits) > 10_000:                 # keep memory bounded when many clients appear
                for k in [k for k, v in self._hits.items() if not v]:
                    del self._hits[k]
            return 0


class DailyCap:
    """A cap on how many times something (a model call) happens per UTC day. A limit of 0 means no cap."""

    def __init__(self, limit: int, clock=time.time):
        self.limit, self._clock = limit, clock
        self._day, self._n = None, 0
        self._lock = threading.Lock()

    def take(self) -> bool:
        if self.limit <= 0:
            return True
        day = int(self._clock() // 86400)
        with self._lock:
            if day != self._day:
                self._day, self._n = day, 0
            if self._n >= self.limit:
                return False
            self._n += 1
            return True


class ToolBudgetExceeded(RuntimeError):
    """One run made more tool calls than allowed. The run stops; nothing is answered from a partial run."""
