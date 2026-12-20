"""Low-overhead event-loop lag detector for the local profiling target."""

import asyncio
import time
from collections import deque


class EventLoopBlockerDetector:
    def __init__(self, threshold_ms: float = 20, interval_ms: float = 5) -> None:
        if threshold_ms <= 0:
            raise ValueError("threshold_ms must be greater than zero")
        if interval_ms <= 0:
            raise ValueError("interval_ms must be greater than zero")

        self.threshold_seconds = threshold_ms / 1000
        self.interval_seconds = interval_ms / 1000
        self.event_count = 0
        self.last_blocker_ms = 0.0
        self.max_blocker_ms = 0.0
        self.recent_events: deque[dict[str, float]] = deque(maxlen=50)

    async def monitor(self) -> None:
        loop = asyncio.get_running_loop()
        next_tick = loop.time() + self.interval_seconds

        while True:
            await asyncio.sleep(max(0.0, next_tick - loop.time()))
            observed_at = loop.time()
            lag_seconds = max(0.0, observed_at - next_tick)

            if lag_seconds >= self.threshold_seconds:
                lag_ms = lag_seconds * 1000
                self.event_count += 1
                self.last_blocker_ms = lag_ms
                self.max_blocker_ms = max(self.max_blocker_ms, lag_ms)
                self.recent_events.append(
                    {"timestamp": time.time(), "lag_ms": lag_ms}
                )

            next_tick += self.interval_seconds
            if next_tick <= observed_at:
                next_tick = observed_at + self.interval_seconds
