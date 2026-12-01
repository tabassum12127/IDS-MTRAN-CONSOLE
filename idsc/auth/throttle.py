"""Failed sign-in back-off (per username and global) and a sign-up rate cap."""

from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import dataclass, field

BASE_S, CAP_S = 1.0, 300.0
GLOBAL_WINDOW_S, GLOBAL_FREE = 60.0, 20


@dataclass
class Throttle:
    """Exponential back-off after failed sign-ins, per key and across all keys.

    After k failures for one username the next attempt must wait BASE_S * 2**(k-1) seconds,
    at most CAP_S. Beyond GLOBAL_FREE failures a minute from anyone, every attempt waits too.
    """

    failures: dict[str, tuple[int, float]] = field(default_factory=dict)
    recent: deque[float] = field(default_factory=deque)
    lock: threading.Lock = field(default_factory=threading.Lock)

    def wait_s(self, key: str, now: float | None = None) -> float:
        """Return how long this key must still wait before another attempt."""
        now = time.monotonic() if now is None else now
        with self.lock:
            while self.recent and now - self.recent[0] > GLOBAL_WINDOW_S:
                self.recent.popleft()
            waits = [0.0]
            k, last = self.failures.get(key.lower(), (0, 0.0))
            if k:
                waits.append(last + min(BASE_S * 2 ** (k - 1), CAP_S) - now)
            extra = len(self.recent) - GLOBAL_FREE
            if extra > 0 and self.recent:
                waits.append(self.recent[-1] + min(BASE_S * 2**extra, CAP_S) - now)
            return max(waits)

    def fail(self, key: str, now: float | None = None) -> None:
        """Record a failed attempt."""
        now = time.monotonic() if now is None else now
        with self.lock:
            k, _ = self.failures.get(key.lower(), (0, 0.0))
            self.failures[key.lower()] = (k + 1, now)
            self.recent.append(now)
            if len(self.failures) > 10_000:  # bounded memory under a username spray
                self.failures.pop(next(iter(self.failures)))

    def succeed(self, key: str) -> None:
        """Forget the failures for a key after a successful sign-in."""
        with self.lock:
            self.failures.pop(key.lower(), None)


@dataclass
class RateCap:
    """Allow at most `limit` events in any `window_s` seconds (for red team sign-ups)."""

    limit: int = 30
    window_s: float = 60.0
    times: deque[float] = field(default_factory=deque)
    lock: threading.Lock = field(default_factory=threading.Lock)

    def allow(self, now: float | None = None) -> bool:
        """Return True and count the event if there is room, else False."""
        now = time.monotonic() if now is None else now
        with self.lock:
            while self.times and now - self.times[0] > self.window_s:
                self.times.popleft()
            if len(self.times) >= self.limit:
                return False
            self.times.append(now)
            return True
