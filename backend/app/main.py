"""Local FastAPI workload target for profiling experiments."""

import asyncio
from contextlib import asynccontextmanager, suppress
from typing import AsyncGenerator

from fastapi import FastAPI, Query

from backend.app.monitoring.event_loop import EventLoopBlockerDetector
from backend.app.workload import handle_request


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    detector = EventLoopBlockerDetector()
    app.state.event_loop_detector = detector
    monitor_task = asyncio.create_task(detector.monitor())
    try:
        yield
    finally:
        monitor_task.cancel()
        with suppress(asyncio.CancelledError):
            await monitor_task


app = FastAPI(title="TachyonPulse Workload", lifespan=lifespan)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/block")
async def block(
    blocking_ms: float = Query(default=50, ge=0, le=2000),
) -> dict[str, float]:
    elapsed_seconds = await handle_request(blocking_ms)
    return {
        "blocking_ms": blocking_ms,
        "elapsed_ms": elapsed_seconds * 1000,
    }


@app.get("/diagnostics/event-loop")
async def event_loop_diagnostics() -> dict[
    str, int | float | list[dict[str, float]]
]:
    detector: EventLoopBlockerDetector = app.state.event_loop_detector
    return {
        "threshold_ms": detector.threshold_seconds * 1000,
        "event_count": detector.event_count,
        "last_blocker_ms": detector.last_blocker_ms,
        "max_blocker_ms": detector.max_blocker_ms,
        "recent_events": list(detector.recent_events),
    }