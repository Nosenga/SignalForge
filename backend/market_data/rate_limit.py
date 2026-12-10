"""Simple in-process rate limiter for API plans with per-minute and per-day caps.

Twelve Data counts credits per calendar minute (12:00:00-12:00:59 UTC), not a
rolling 60 seconds, so this limiter uses calendar-minute buckets too.
"""
import threading
import time
from datetime import datetime, timezone

from .base import ProviderError


def seconds_to_next_minute(margin: float = 1.0) -> float:
    now = time.time()
    return 60 - (now % 60) + margin


class RateLimiter:
    def __init__(self, per_minute: int, per_day: int):
        self.per_minute = per_minute
        self.per_day = per_day
        self._lock = threading.Lock()
        self._minute_key = None         # UTC minute the counter belongs to
        self._minute_count = 0
        self._day = None                # UTC date the counter belongs to
        self._day_count = 0

    def _roll(self) -> None:
        now = time.time()
        key = int(now // 60)
        if key != self._minute_key:
            self._minute_key, self._minute_count = key, 0
        today = datetime.now(timezone.utc).date()
        if today != self._day:
            self._day, self._day_count = today, 0

    def acquire(self, max_wait: float = 65.0) -> None:
        """Take one call slot. Waits for the next minute if needed; fails fast when the daily budget is used up."""
        deadline = time.monotonic() + max_wait
        while True:
            with self._lock:
                self._roll()
                if self._day_count >= self.per_day:
                    raise ProviderError(
                        f"Daily API budget used up ({self.per_day} calls). Resets at 00:00 UTC."
                    )
                if self._minute_count < self.per_minute:
                    self._minute_count += 1
                    self._day_count += 1
                    return
                wait = seconds_to_next_minute()
            if time.monotonic() + wait > deadline:
                raise ProviderError("Per-minute API limit reached, try again in a minute.")
            time.sleep(wait)

    def fill_minute(self) -> None:
        """Mark the current minute as used up (e.g. after the provider says so)."""
        with self._lock:
            self._roll()
            self._minute_count = self.per_minute

    def status(self) -> dict:
        with self._lock:
            self._roll()
            return {
                "calls_this_minute": self._minute_count,
                "per_minute_limit": self.per_minute,
                "calls_today": self._day_count,
                "per_day_limit": self.per_day,
            }
