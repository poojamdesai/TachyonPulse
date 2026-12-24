"""In-process statistical sampling profiler targeting Python threads."""

from __future__ import annotations

import asyncio
from collections import deque
import threading
import time

from backend.app.analyzer.folded import compile_folded_stacks
from backend.app.profiler.base import (
    CaptureResult,
    ProfilerStatus,
    StackSample,
    extract_thread_stack,
)


class InProcessSamplingProfiler:
    """Background-thread sampler that records root-to-leaf stacks via ``sys._current_frames``."""

    name = "in_process_sampling"

    def __init__(
        self,
        *,
        default_interval_ms: float = 10.0,
        default_max_samples: int = 20_000,
    ) -> None:
        if default_interval_ms <= 0:
            raise ValueError("default_interval_ms must be greater than zero")
        if default_max_samples <= 0:
            raise ValueError("default_max_samples must be greater than zero")

        self.default_interval_ms = default_interval_ms
        self.default_max_samples = default_max_samples

        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._worker: threading.Thread | None = None
        self._running = False
        self._target_thread_id: int | None = None
        self._interval_ms: float | None = None
        self._label: str | None = None
        self._include_locations = False
        self._started_at: float | None = None
        self._stopped_at: float | None = None
        self._samples: deque[StackSample] = deque(maxlen=default_max_samples)
        self._dropped_samples = 0

    def _status_unlocked(self) -> ProfilerStatus:
        elapsed_ms = 0.0
        if self._started_at is not None:
            end_time = time.perf_counter() if self._running else (self._stopped_at or time.perf_counter())
            elapsed_ms = max(0.0, (end_time - self._started_at) * 1000.0)

        return ProfilerStatus(
            running=self._running,
            backend=self.name,
            target_thread_id=self._target_thread_id,
            interval_ms=self._interval_ms,
            sample_count=len(self._samples),
            dropped_samples=self._dropped_samples,
            elapsed_ms=elapsed_ms,
            label=self._label,
            include_locations=self._include_locations,
        )

    def status(self) -> ProfilerStatus:
        with self._lock:
            return self._status_unlocked()

    def start(
        self,
        *,
        interval_ms: float | None = None,
        max_samples: int | None = None,
        target_thread_id: int | None = None,
        label: str | None = None,
        include_locations: bool = False,
    ) -> ProfilerStatus:
        effective_interval = (
            self.default_interval_ms if interval_ms is None else interval_ms
        )
        effective_max = self.default_max_samples if max_samples is None else max_samples
        if effective_interval <= 0:
            raise ValueError("interval_ms must be greater than zero")
        if effective_max <= 0:
            raise ValueError("max_samples must be greater than zero")

        target_id = threading.get_ident() if target_thread_id is None else target_thread_id

        with self._lock:
            if self._running:
                raise RuntimeError("Profiler session is already running")

            self._stop_event.clear()
            self._running = True
            self._target_thread_id = target_id
            self._interval_ms = effective_interval
            self._label = label.strip() if isinstance(label, str) and label.strip() else None
            self._include_locations = include_locations
            self._samples = deque(maxlen=effective_max)
            self._dropped_samples = 0
            self._started_at = time.perf_counter()
            self._stopped_at = None

            interval_seconds = effective_interval / 1000.0
            worker = threading.Thread(
                target=self._run_loop,
                args=(target_id, interval_seconds, include_locations),
                name="tachyonpulse-sampler",
                daemon=True,
            )
            self._worker = worker
            worker.start()
            return self._status_unlocked()

    def _run_loop(
        self,
        target_thread_id: int,
        interval_seconds: float,
        include_locations: bool,
    ) -> None:
        while not self._stop_event.is_set():
            frames = extract_thread_stack(
                target_thread_id, include_locations=include_locations
            )
            if frames:
                sample = StackSample(
                    timestamp=time.time(),
                    thread_id=target_thread_id,
                    frames=frames,
                )
                with self._lock:
                    if not self._running:
                        break
                    if (
                        self._samples.maxlen is not None
                        and len(self._samples) == self._samples.maxlen
                    ):
                        self._dropped_samples += 1
                    self._samples.append(sample)
            self._stop_event.wait(interval_seconds)

    def stop(self) -> CaptureResult:
        with self._lock:
            if not self._running:
                raise RuntimeError("Profiler session is not running")
            self._running = False
            self._stop_event.set()
            worker = self._worker
            self._worker = None

        if worker is not None and worker is not threading.current_thread():
            worker.join(timeout=2.0)

        with self._lock:
            self._stopped_at = time.perf_counter()
            elapsed_ms = (
                max(0.0, (self._stopped_at - self._started_at) * 1000.0)
                if self._started_at is not None
                else 0.0
            )
            samples = list(self._samples)
            dropped = self._dropped_samples
            interval_ms = self._interval_ms or self.default_interval_ms
            target_id = self._target_thread_id or threading.get_ident()
            label = self._label
            folded = compile_folded_stacks(sample.frames for sample in samples)

        return CaptureResult(
            samples=samples,
            sample_count=len(samples),
            dropped_samples=dropped,
            duration_ms=elapsed_ms,
            interval_ms=interval_ms,
            target_thread_id=target_id,
            folded_stacks=folded,
            label=label,
        )

    def get_samples(self) -> list[StackSample]:
        with self._lock:
            return list(self._samples)

    def compile_current(self) -> str:
        with self._lock:
            return compile_folded_stacks(sample.frames for sample in self._samples)

    def clear(self) -> int:
        with self._lock:
            removed = len(self._samples)
            self._samples.clear()
            self._dropped_samples = 0
            if not self._running:
                self._started_at = None
                self._stopped_at = None
                self._label = None
            return removed

    def capture_sync(
        self,
        *,
        duration_ms: float = 250.0,
        interval_ms: float | None = None,
        max_samples: int | None = None,
        target_thread_id: int | None = None,
        label: str | None = None,
        include_locations: bool = False,
    ) -> CaptureResult:
        """Run a standalone blocking capture using an isolated sampler instance."""
        if duration_ms <= 0:
            raise ValueError("duration_ms must be greater than zero")
        effective_interval = (
            self.default_interval_ms if interval_ms is None else interval_ms
        )
        effective_max = self.default_max_samples if max_samples is None else max_samples
        target_id = threading.get_ident() if target_thread_id is None else target_thread_id

        sampler = InProcessSamplingProfiler(
            default_interval_ms=effective_interval,
            default_max_samples=effective_max,
        )
        sampler.start(
            interval_ms=effective_interval,
            max_samples=effective_max,
            target_thread_id=target_id,
            label=label,
            include_locations=include_locations,
        )
        try:
            time.sleep(duration_ms / 1000.0)
        finally:
            result = sampler.stop()
        return result

    async def capture_async(
        self,
        *,
        duration_ms: float = 250.0,
        interval_ms: float | None = None,
        max_samples: int | None = None,
        target_thread_id: int | None = None,
        label: str | None = None,
        include_locations: bool = False,
    ) -> CaptureResult:
        """Run a non-blocking timed capture of the current event-loop thread."""
        if duration_ms <= 0:
            raise ValueError("duration_ms must be greater than zero")
        effective_interval = (
            self.default_interval_ms if interval_ms is None else interval_ms
        )
        effective_max = self.default_max_samples if max_samples is None else max_samples
        target_id = threading.get_ident() if target_thread_id is None else target_thread_id

        sampler = InProcessSamplingProfiler(
            default_interval_ms=effective_interval,
            default_max_samples=effective_max,
        )
        sampler.start(
            interval_ms=effective_interval,
            max_samples=effective_max,
            target_thread_id=target_id,
            label=label,
            include_locations=include_locations,
        )
        try:
            await asyncio.sleep(duration_ms / 1000.0)
        finally:
            result = sampler.stop()
        return result
