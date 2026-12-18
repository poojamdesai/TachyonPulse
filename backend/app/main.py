"""Local FastAPI workload target for profiling experiments."""

from fastapi import FastAPI, Query

from backend.app.workload import handle_request

app = FastAPI(title="TachyonPulse Workload")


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