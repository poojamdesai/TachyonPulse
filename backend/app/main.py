"""Local FastAPI workload target for profiling experiments."""

import asyncio
from contextlib import asynccontextmanager, suppress
from typing import AsyncGenerator

from fastapi import FastAPI, Query
from fastapi.responses import PlainTextResponse

from backend.app.analyzer.snapshot import SnapshotStore
from backend.app.analyzer.folded import compile_folded_stacks
from backend.app.monitoring.event_loop import EventLoopBlockerDetector
from backend.app.workload import handle_request


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    detector = EventLoopBlockerDetector()
    app.state.snapshot_store = SnapshotStore()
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


@app.post("/snapshots")
async def create_snapshot(
    label: str = Query(default="Profile snapshot", max_length=100),
) -> dict[str, str | float]:
    store: SnapshotStore = app.state.snapshot_store
    folded_stacks = compile_folded_stacks(
        [
            ["uvicorn", "route", "handle_request", "time.sleep"],
            ["uvicorn", "route", "handle_request", "time.sleep"],
            ["uvicorn", "route", "health"],
        ]
    )
    snapshot = store.create(label, folded_stacks)
    return {
        "id": snapshot.id,
        "created_at": snapshot.created_at,
        "label": snapshot.label,
    }


@app.get("/snapshots")
async def list_snapshots() -> list[dict[str, str | float]]:
    store: SnapshotStore = app.state.snapshot_store
    return [
        {
            "id": snapshot.id,
            "created_at": snapshot.created_at,
            "label": snapshot.label,
        }
        for snapshot in store.list()
    ]


@app.get("/snapshots/{snapshot_id}")
async def get_snapshot(snapshot_id: str) -> dict[str, str | float]:
    store: SnapshotStore = app.state.snapshot_store
    snapshot = store.get(snapshot_id)
    if snapshot is None:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="Snapshot not found")
    return {
        "id": snapshot.id,
        "created_at": snapshot.created_at,
        "label": snapshot.label,
        "folded_stacks": snapshot.folded_stacks,
    }


@app.get("/snapshots/{snapshot_id}/folded")
async def export_snapshot(snapshot_id: str) -> PlainTextResponse:
    store: SnapshotStore = app.state.snapshot_store
    snapshot = store.get(snapshot_id)
    if snapshot is None:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="Snapshot not found")
    return PlainTextResponse(
        snapshot.folded_stacks,
        media_type="text/plain",
        headers={"Content-Disposition": f'attachment; filename="{snapshot_id}.folded"'},
    )