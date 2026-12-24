"""Low-overhead event-loop lag detector with stall culprit stack capture."""

from __future__ import annotations

import asyncio
from collections import deque
import threading
import time
from typing import Any

from backend.app.profiler.base import extract_thread_stack


class EventLoopBlockerDetector:
    """Monitors asyncio scheduling lag and optionally captures culprit stacks."""

    def __init__(
        self,
        threshold_ms: float = 20,
        interval_ms: float = 5,
        *,
        max_events: int = 50,
        capture_stacks: bool = True,
    ) -> None:
        if threshold_ms <= 0:
            raise ValueError("threshold_ms must be greater than zero")
        if interval_ms <= 0:
            raise ValueError("interval_ms must be greater than zero")
        if max_events <= 0:
            raise ValueError("max_events must be greater than zero")

        self.threshold_seconds = threshold_ms / 1000
        self.interval_seconds = interval_ms / 1000
        self.max_events = max_events
        self.capture_stacks = capture_stacks

        self._lock = threading.Lock()
        self.event_count = 0
        self.last_blocker_ms = 0.0
        self.max_blocker_ms = 0.0
        self.recent_events: deque[dict[str, Any]] = deque(maxlen=max_events)

        self._loop_thread_id: int | None = None
        self._heartbeat_at = 0.0
        self._heartbeat_seq = 0
        self._captured_seq = -1
        self._captured_stack: list[str] = []

    def _watchdog_loop(self, stop_event: threading.Event, poll_seconds: float) -> None:
        while not stop_event.is_set():
            with self._lock:
                thread_id = self._loop_thread_id
                heartbeat_at = self._heartbeat_at
                seq = self._heartbeat_seq
                already_captured = self._captured_seq == seq

            if (
                thread_id is not None
                and heartbeat_at > 0.0
                and not already_captured
                and (time.monotonic() - heartbeat_at) >= self.threshold_seconds
            ):
                stack = extract_thread_stack(thread_id)
                if stack:
                    with self._lock:
                        if self._heartbeat_seq == seq and self._captured_seq != seq:
                            self._captured_stack = stack
                            self._captured_seq = seq

            stop_event.wait(poll_seconds)

    async def monitor(self) -> None:
        loop = asyncio.get_running_loop()
        next_tick = loop.time() + self.interval_seconds
        stop_event = threading.Event()
        watchdog: threading.Thread | None = None

        with self._lock:
            self._loop_thread_id = threading.get_ident()
            self._heartbeat_at = time.monotonic()
            self._heartbeat_seq += 1
            self._captured_seq = -1
            self._captured_stack = []

        if self.capture_stacks:
            poll_seconds = max(0.002, min(self.interval_seconds, self.threshold_seconds / 3.0))
            watchdog = threading.Thread(
                target=self._watchdog_loop,
                args=(stop_event, poll_seconds),
                name="tachyonpulse-stall-watchdog",
                daemon=True,
            )
            watchdog.start()

        try:
            while True:
                with self._lock:
                    current_seq = self._heartbeat_seq + 1
                    self._heartbeat_seq = current_seq
                    self._heartbeat_at = time.monotonic()

                await asyncio.sleep(max(0.0, next_tick - loop.time()))
                observed_at = loop.time()
                lag_seconds = max(0.0, observed_at - next_tick)

                if lag_seconds >= self.threshold_seconds:
                    lag_ms = lag_seconds * 1000
                    with self._lock:
                        stack = (
                            list(self._captured_stack)
                            if self._captured_seq == current_seq and self._captured_stack
                            else []
                        )
                        if self._captured_seq == current_seq:
                            self._captured_stack = []
                            self._captured_seq = -1

                        event: dict[str, Any] = {
                            "timestamp": time.time(),
                            "lag_ms": lag_ms,
                        }
                        if stack:
                            event["top_frame"] = stack[-1]
                            event["stack"] = stack

                        self.event_count += 1
                        self.last_blocker_ms = lag_ms
                        self.max_blocker_ms = max(self.max_blocker_ms, lag_ms)
                        self.recent_events.append(event)

                next_tick += self.interval_seconds
                if next_tick <= observed_at:
                    next_tick = observed_at + self.interval_seconds
        finally:
            stop_event.set()
            if watchdog is not None:
                watchdog.join(timeout=1.0)
            with self._lock:
                self._loop_thread_id = None
                self._heartbeat_at = 0.0
                self._captured_seq = -1
                self._captured_stack = []

    def reset(self) -> None:
        """Clear recorded stall metrics and history."""
        with self._lock:
            self.event_count = 0
            self.last_blocker_ms = 0.0
            self.max_blocker_ms = 0.0
            self.recent_events.clear()
            self._captured_seq = -1
            self._captured_stack = []

    def summarize_blockers(self, limit: int = 10) -> list[dict[str, Any]]:
        """Group recent stall events by culprit leaf frame."""
        if limit <= 0:
            return []

        with self._lock:
            events = list(self.recent_events)

        grouped: dict[str, dict[str, Any]] = {}
        for event in events:
            top_frame = event.get("top_frame")
            if not isinstance(top_frame, str) or not top_frame:
                continue
            lag_ms = float(event["lag_ms"])
            entry = grouped.get(top_frame)
            if entry is None:
                entry = {
                    "top_frame": top_frame,
                    "count": 0,
                    "total_lag_ms": 0.0,
                    "max_lag_ms": 0.0,
                    "sample_stack": list(event.get("stack") or []),
                }
                grouped[top_frame] = entry
            entry["count"] += 1
            entry["total_lag_ms"] += lag_ms
            if lag_ms > entry["max_lag_ms"]:
                entry["max_lag_ms"] = lag_ms
                if event.get("stack"):
                    entry["sample_stack"] = list(event["stack"])

        summaries = [
            {
                "top_frame": entry["top_frame"],
                "count": entry["count"],
                "total_lag_ms": entry["total_lag_ms"],
                "max_lag_ms": entry["max_lag_ms"],
                "avg_lag_ms": entry["total_lag_ms"] / entry["count"],
                "sample_stack": entry["sample_stack"],
            }
            for entry in grouped.values()
        ]
        summaries.sort(key=lambda item: (-item["total_lag_ms"], -item["count"], item["top_frame"]))
        return summaries[:limit]

    def recent_stacks(self) -> list[list[str]]:
        """Return captured culprit stacks from recent stall events."""
        with self._lock:
            return [
                list(event["stack"])
                for event in self.recent_events
                if isinstance(event.get("stack"), list) and event["stack"]
            ]

    def diagnostics(self, *, blocker_limit: int = 10) -> dict[str, Any]:
        """Return a thread-safe snapshot of current event-loop diagnostics."""
        with self._lock:
            snapshot = {
                "threshold_ms": self.threshold_seconds * 1000,
                "event_count": self.event_count,
                "last_blocker_ms": self.last_blocker_ms,
                "max_blocker_ms": self.max_blocker_ms,
                "recent_events": [dict(event) for event in self.recent_events],
            }
        snapshot["top_blockers"] = self.summarize_blockers(limit=blocker_limit)
        return snapshot
