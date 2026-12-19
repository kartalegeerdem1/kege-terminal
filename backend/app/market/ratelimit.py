"""REST ağırlık bütçesi (Binance IP ağırlık sınırı) için asenkron sınırlayıcı."""
from __future__ import annotations

import asyncio
import time


class WeightLimiter:
    """Kayan 60 sn pencerede ağırlık bütçesi. Sunucunun bildirdiği kullanılan ağırlığı da dikkate alır."""

    def __init__(self, budget_per_min: int, clock=time.monotonic) -> None:
        self.budget = budget_per_min
        self._clock = clock
        self._events: list[tuple[float, int]] = []
        self._server_used = 0
        self._server_at = 0.0
        self._blocked_until = 0.0
        self._lock = asyncio.Lock()

    def _used(self, now: float) -> int:
        self._events = [(t, w) for (t, w) in self._events if now - t < 60]
        local = sum(w for _, w in self._events)
        server = self._server_used if now - self._server_at < 60 else 0
        return max(local, server)

    def wait_time(self, weight: int) -> float:
        now = self._clock()
        if now < self._blocked_until:
            return self._blocked_until - now
        if self._used(now) + weight <= self.budget:
            return 0.0
        if not self._events:
            return 1.0
        return max(0.05, 60 - (now - self._events[0][0]))

    async def acquire(self, weight: int) -> None:
        async with self._lock:
            while True:
                w = self.wait_time(weight)
                if w <= 0:
                    self._events.append((self._clock(), weight))
                    return
                await asyncio.sleep(min(w, 5))

    def report_server_usage(self, used: int) -> None:
        self._server_used = used
        self._server_at = self._clock()

    def block_for(self, seconds: float) -> None:
        self._blocked_until = max(self._blocked_until, self._clock() + seconds)

    @property
    def used(self) -> int:
        return self._used(self._clock())
