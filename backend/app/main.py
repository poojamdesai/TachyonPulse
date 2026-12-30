"""Local FastAPI profiling backend and workload target for TachyonPulse."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager, suppress
import json
from pathlib import Path
from typing import Any, AsyncGenerator

from fastapi import Body, FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, PlainTextResponse, StreamingResponse

from backend.app.analyzer.folded import (
    build_flamegraph_tree,
    compile_folded_stacks,
    diff_folded_stacks,
    summarize_hotspots,
)
from backend.app.analyzer.report import build_html_report
from backend.app.analyzer.snapshot import ProfileSnapshot, SnapshotStore
from backend.app.config import Settings
from backend.app.monitoring.event_loop import EventLoopBlockerDetector
from backend.app.profiler.base import (
    CaptureResult,
    ProfilerStatus,
    inspect_asyncio_tasks,
)
from backend.app.profiler.external import get_profiler_capabilities
from backend.app.profiler.sampler import InProcessSamplingProfiler
from backend.app.schemas import (
    BenchmarkRequest,
    BenchmarkResponse,
    BlockResponse,
    CreateSnapshotRequest,
    DeleteSnapshotResponse,
    DiagnosticsResetResponse,
    EventLoopDiagnosticsResponse,
    FlamegraphNode,
    HealthResponse,
    HotspotsResponse,
    ProfilerCapabilitiesResponse,
    ProfilerCaptureRequest,
    ProfilerStartRequest,
    ProfilerStatusResponse,
    ProfilerStopResponse,
    SnapshotCreatedResponse,
    SnapshotDetailResponse,
    SnapshotDiffResponse,
    SnapshotSummaryResponse,
    TasksResponse,
    UpdateSnapshotRequest,
)
from backend.app.workload import handle_request, run_benchmark, run_cpu_spike

_DASHBOARD_PATH = Path(__file__).resolve().parent / "static" / "dashboard.html"

_DEMO_SAMPLES: tuple[list[str], ...] = (
    ["uvicorn", "route", "handle_request", "time.sleep"],
    ["uvicorn", "route", "handle_request", "time.sleep"],
    ["uvicorn", "route", "health"],
)


def _to_status_response(status: ProfilerStatus) -> ProfilerStatusResponse:
    return ProfilerStatusResponse(
        running=status.running,
        backend=status.backend,
        target_thread_id=status.target_thread_id,
        interval_ms=status.interval_ms,
        sample_count=status.sample_count,
        dropped_samples=status.dropped_samples,
        elapsed_ms=status.elapsed_ms,
        label=status.label,
        include_locations=status.include_locations,
    )


def _to_snapshot_created(snapshot: ProfileSnapshot) -> SnapshotCreatedResponse:
    return SnapshotCreatedResponse(
        id=snapshot.id,
        created_at=snapshot.created_at,
        label=snapshot.label,
        sample_count=snapshot.sample_count,
        source=snapshot.source,
        duration_ms=snapshot.duration_ms,
    )


def _to_snapshot_summary(snapshot: ProfileSnapshot) -> SnapshotSummaryResponse:
    return SnapshotSummaryResponse(
        id=snapshot.id,
        created_at=snapshot.created_at,
        label=snapshot.label,
        sample_count=snapshot.sample_count,
        source=snapshot.source,
        duration_ms=snapshot.duration_ms,
    )


def _to_snapshot_detail(snapshot: ProfileSnapshot) -> SnapshotDetailResponse:
    return SnapshotDetailResponse(
        id=snapshot.id,
        created_at=snapshot.created_at,
        label=snapshot.label,
        sample_count=snapshot.sample_count,
        source=snapshot.source,
        duration_ms=snapshot.duration_ms,
        folded_stacks=snapshot.folded_stacks,
        sampling_interval_ms=snapshot.sampling_interval_ms,
        metadata=snapshot.metadata,
    )


def _require_snapshot(store: SnapshotStore, snapshot_id: str) -> ProfileSnapshot:
    snapshot = store.get(snapshot_id)
    if snapshot is None:
        raise HTTPException(status_code=404, detail="Snapshot not found")
    return snapshot


def _save_capture_snapshot(
    store: SnapshotStore,
    result: CaptureResult,
    *,
    label: str | None = None,
    source: str = "profiler",
    metadata: dict[str, object] | None = None,
) -> ProfileSnapshot:
    effective_metadata: dict[str, object] = {
        "target_thread_id": result.target_thread_id,
        "dropped_samples": result.dropped_samples,
        "backend": "in_process_sampling",
    }
    if metadata:
        effective_metadata.update(metadata)
    return store.create(
        label or result.label or "Captured profile",
        result.folded_stacks,
        sample_count=result.sample_count,
        duration_ms=result.duration_ms,
        source=source,
        sampling_interval_ms=result.interval_ms,
        metadata=effective_metadata,
    )


def _build_live_telemetry(app: FastAPI) -> dict[str, Any]:
    """Assemble live diagnostics, profiler status, and task count for streams."""
    detector: EventLoopBlockerDetector = app.state.event_loop_detector
    profiler: InProcessSamplingProfiler = app.state.profiler
    store: SnapshotStore = app.state.snapshot_store
    diag = detector.diagnostics()
    status = profiler.status()
    return {
        "event_loop": {
            "threshold_ms": diag["threshold_ms"],
            "event_count": diag["event_count"],
            "last_blocker_ms": diag["last_blocker_ms"],
            "max_blocker_ms": diag["max_blocker_ms"],
            "top_blockers": diag["top_blockers"],
        },
        "profiler": _to_status_response(status).model_dump(),
        "snapshot_count": store.count(),
        "task_count": len(inspect_asyncio_tasks()),
    }


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the TachyonPulse FastAPI application."""
    runtime_settings = settings or Settings.from_env()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
        detector = EventLoopBlockerDetector(
            threshold_ms=runtime_settings.stall_threshold_ms,
            interval_ms=runtime_settings.monitor_interval_ms,
            max_events=runtime_settings.max_stall_events,
            capture_stacks=runtime_settings.capture_stall_stacks,
        )
        profiler = InProcessSamplingProfiler(
            default_interval_ms=runtime_settings.default_sampling_interval_ms,
            default_max_samples=runtime_settings.max_samples,
        )
        app.state.settings = runtime_settings
        app.state.snapshot_store = SnapshotStore(
            max_snapshots=runtime_settings.max_snapshots
        )
        app.state.event_loop_detector = detector
        app.state.profiler = profiler
        monitor_task = asyncio.create_task(detector.monitor())
        try:
            yield
        finally:
            if profiler.status().running:
                with suppress(RuntimeError):
                    profiler.stop()
            monitor_task.cancel()
            with suppress(asyncio.CancelledError):
                await monitor_task

    app = FastAPI(
        title="TachyonPulse Workload",
        description="Local asyncio latency profiling, event-loop stall detection, and snapshot analysis API.",
        version="0.2.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(runtime_settings.cors_origins),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # ------------------------------------------------------------------
    # Dashboard UI & live telemetry streaming
    # ------------------------------------------------------------------

    @app.get("/", response_class=HTMLResponse, tags=["dashboard"], include_in_schema=False)
    @app.get("/dashboard", response_class=HTMLResponse, tags=["dashboard"])
    async def dashboard() -> HTMLResponse:
        return HTMLResponse(_DASHBOARD_PATH.read_text(encoding="utf-8"))

    @app.get("/stream/live", tags=["streaming"])
    async def stream_live(
        interval_s: float = Query(default=2.0, ge=0.2, le=30.0),
    ) -> StreamingResponse:
        async def event_generator() -> AsyncGenerator[str, None]:
            while True:
                payload = json.dumps(_build_live_telemetry(app))
                yield f"data: {payload}\n\n"
                await asyncio.sleep(interval_s)

        return StreamingResponse(
            event_generator(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache"},
        )

    @app.websocket("/ws/live")
    async def websocket_live(
        websocket: WebSocket,
        interval_s: float = Query(default=2.0, ge=0.2, le=30.0),
    ) -> None:
        await websocket.accept()
        try:
            while True:
                await websocket.send_json(_build_live_telemetry(app))
                await asyncio.sleep(interval_s)
        except WebSocketDisconnect:
            return

    # ------------------------------------------------------------------
    # Health & workload target
    # ------------------------------------------------------------------

    @app.get("/health", response_model=HealthResponse, tags=["workload"])
    async def health() -> HealthResponse:
        return HealthResponse(status="ok")

    @app.get("/block", response_model=BlockResponse, tags=["workload"])
    async def block(
        blocking_ms: float = Query(default=50, ge=0, le=2000),
    ) -> BlockResponse:
        elapsed_seconds = await handle_request(blocking_ms)
        return BlockResponse(
            blocking_ms=blocking_ms,
            elapsed_ms=elapsed_seconds * 1000,
        )

    @app.get("/cpu-spike", response_model=BlockResponse, tags=["workload"])
    async def cpu_spike(
        duration_ms: float = Query(default=50, ge=0, le=2000),
    ) -> BlockResponse:
        elapsed_seconds = await run_cpu_spike(duration_ms)
        return BlockResponse(
            blocking_ms=duration_ms,
            elapsed_ms=elapsed_seconds * 1000,
        )

    @app.post("/benchmark", response_model=BenchmarkResponse, tags=["workload"])
    async def benchmark(payload: BenchmarkRequest) -> BenchmarkResponse:
        store: SnapshotStore = app.state.snapshot_store
        profiler: InProcessSamplingProfiler = app.state.profiler
        snapshot_created: SnapshotCreatedResponse | None = None

        if payload.profile:
            bench_sampler = InProcessSamplingProfiler(
                default_interval_ms=payload.sampling_interval_ms,
                default_max_samples=profiler.default_max_samples,
            )
            bench_sampler.start(
                interval_ms=payload.sampling_interval_ms,
                label=payload.label
                or f"Benchmark {payload.requests}x{payload.concurrency} ({payload.blocking_ms}ms)",
            )
            try:
                result = await run_benchmark(
                    payload.requests, payload.concurrency, payload.blocking_ms
                )
            finally:
                capture = bench_sampler.stop()
            saved = _save_capture_snapshot(
                store,
                capture,
                label=capture.label,
                source="benchmark",
                metadata={
                    "requests": payload.requests,
                    "concurrency": payload.concurrency,
                    "blocking_ms": payload.blocking_ms,
                },
            )
            snapshot_created = _to_snapshot_created(saved)
        else:
            result = await run_benchmark(
                payload.requests, payload.concurrency, payload.blocking_ms
            )

        return BenchmarkResponse(
            python_version=str(result["python_version"]),
            requests=int(result["requests"]),
            concurrency=int(result["concurrency"]),
            blocking_ms=float(result["blocking_ms"]),
            elapsed_seconds=float(result["elapsed_seconds"]),
            requests_per_second=float(result["requests_per_second"]),
            p50_ms=float(result["p50_ms"]),
            p99_ms=float(result["p99_ms"]),
            snapshot=snapshot_created,
        )

    # ------------------------------------------------------------------
    # Event-loop diagnostics
    # ------------------------------------------------------------------

    @app.get(
        "/diagnostics/event-loop",
        response_model=EventLoopDiagnosticsResponse,
        tags=["diagnostics"],
    )
    async def event_loop_diagnostics(
        blocker_limit: int = Query(default=10, ge=1, le=50),
    ) -> EventLoopDiagnosticsResponse:
        detector: EventLoopBlockerDetector = app.state.event_loop_detector
        return EventLoopDiagnosticsResponse.model_validate(
            detector.diagnostics(blocker_limit=blocker_limit)
        )

    @app.post(
        "/diagnostics/event-loop/reset",
        response_model=DiagnosticsResetResponse,
        tags=["diagnostics"],
    )
    async def reset_event_loop_diagnostics() -> DiagnosticsResetResponse:
        detector: EventLoopBlockerDetector = app.state.event_loop_detector
        detector.reset()
        return DiagnosticsResetResponse(status="reset", event_count=0)

    # ------------------------------------------------------------------
    # Sampling profiler control & live task inspection
    # ------------------------------------------------------------------

    @app.get(
        "/profiler/capabilities",
        response_model=ProfilerCapabilitiesResponse,
        tags=["profiler"],
    )
    async def profiler_capabilities() -> ProfilerCapabilitiesResponse:
        return ProfilerCapabilitiesResponse.model_validate(get_profiler_capabilities())

    @app.get(
        "/profiler/status",
        response_model=ProfilerStatusResponse,
        tags=["profiler"],
    )
    async def profiler_status() -> ProfilerStatusResponse:
        profiler: InProcessSamplingProfiler = app.state.profiler
        return _to_status_response(profiler.status())

    @app.post(
        "/profiler/start",
        response_model=ProfilerStatusResponse,
        tags=["profiler"],
    )
    async def profiler_start(
        payload: ProfilerStartRequest = Body(default_factory=ProfilerStartRequest),
    ) -> ProfilerStatusResponse:
        profiler: InProcessSamplingProfiler = app.state.profiler
        try:
            status = profiler.start(
                interval_ms=payload.interval_ms,
                max_samples=payload.max_samples,
                label=payload.label,
                include_locations=payload.include_locations,
            )
        except RuntimeError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return _to_status_response(status)

    @app.post(
        "/profiler/stop",
        response_model=ProfilerStopResponse,
        tags=["profiler"],
    )
    async def profiler_stop(
        save_snapshot: bool = Query(default=True),
        label: str | None = Query(default=None, max_length=100),
    ) -> ProfilerStopResponse:
        profiler: InProcessSamplingProfiler = app.state.profiler
        store: SnapshotStore = app.state.snapshot_store
        try:
            result = profiler.stop()
        except RuntimeError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

        created: SnapshotCreatedResponse | None = None
        if save_snapshot:
            snapshot = _save_capture_snapshot(
                store,
                result,
                label=label or result.label or "Session profile",
                source="profiler",
            )
            created = _to_snapshot_created(snapshot)

        return ProfilerStopResponse(
            status=_to_status_response(profiler.status()),
            sample_count=result.sample_count,
            dropped_samples=result.dropped_samples,
            duration_ms=result.duration_ms,
            folded_stacks=result.folded_stacks,
            snapshot=created,
        )

    @app.post(
        "/profiler/capture",
        response_model=SnapshotDetailResponse,
        tags=["profiler"],
    )
    async def profiler_capture(
        payload: ProfilerCaptureRequest = Body(default_factory=ProfilerCaptureRequest),
    ) -> SnapshotDetailResponse:
        profiler: InProcessSamplingProfiler = app.state.profiler
        store: SnapshotStore = app.state.snapshot_store
        result = await profiler.capture_async(
            duration_ms=payload.duration_ms,
            interval_ms=payload.interval_ms,
            label=payload.label,
            include_locations=payload.include_locations,
        )
        snapshot = _save_capture_snapshot(
            store,
            result,
            label=payload.label,
            source="profiler",
        )
        return _to_snapshot_detail(snapshot)

    @app.get("/profiler/tasks", response_model=TasksResponse, tags=["profiler"])
    async def profiler_tasks(
        include_locations: bool = Query(default=False),
    ) -> TasksResponse:
        tasks = inspect_asyncio_tasks(include_locations=include_locations)
        return TasksResponse.model_validate({"task_count": len(tasks), "tasks": tasks})

    # ------------------------------------------------------------------
    # Profile snapshots & analysis
    # ------------------------------------------------------------------

    @app.post("/snapshots", response_model=SnapshotCreatedResponse, tags=["snapshots"])
    async def create_snapshot(
        label: str = Query(default="Profile snapshot", max_length=100),
        payload: CreateSnapshotRequest | None = Body(default=None),
    ) -> SnapshotCreatedResponse:
        store: SnapshotStore = app.state.snapshot_store
        profiler: InProcessSamplingProfiler = app.state.profiler
        detector: EventLoopBlockerDetector = app.state.event_loop_detector

        effective_label = (
            payload.label.strip()
            if payload is not None and payload.label and payload.label.strip()
            else label
        )
        metadata: dict[str, object] = dict(payload.metadata) if payload else {}
        duration_ms: float | None = None
        sampling_interval_ms: float | None = None

        if payload is not None and payload.folded_stacks is not None:
            folded_stacks = payload.folded_stacks
            source = "custom"
        elif payload is not None and payload.samples is not None:
            folded_stacks = compile_folded_stacks(payload.samples)
            source = "custom"
        else:
            buffered = profiler.get_samples()
            if buffered:
                folded_stacks = compile_folded_stacks(
                    sample.frames for sample in buffered
                )
                status = profiler.status()
                duration_ms = status.elapsed_ms
                sampling_interval_ms = status.interval_ms
                source = "profiler"
            else:
                stall_stacks = detector.recent_stacks()
                if stall_stacks:
                    folded_stacks = compile_folded_stacks(stall_stacks)
                    source = "stall_history"
                    metadata.setdefault("stall_event_count", len(stall_stacks))
                else:
                    folded_stacks = compile_folded_stacks(_DEMO_SAMPLES)
                    source = "demo"
                    metadata.setdefault(
                        "note",
                        "No live profiler or stall samples captured yet; populated with demonstration stacks.",
                    )

        snapshot = store.create(
            effective_label,
            folded_stacks,
            duration_ms=duration_ms,
            source=source,
            sampling_interval_ms=sampling_interval_ms,
            metadata=metadata,
        )
        return _to_snapshot_created(snapshot)

    @app.get(
        "/snapshots",
        response_model=list[SnapshotSummaryResponse],
        tags=["snapshots"],
    )
    async def list_snapshots() -> list[SnapshotSummaryResponse]:
        store: SnapshotStore = app.state.snapshot_store
        return [_to_snapshot_summary(snapshot) for snapshot in store.list()]

    @app.get(
        "/snapshots/{snapshot_id}",
        response_model=SnapshotDetailResponse,
        tags=["snapshots"],
    )
    async def get_snapshot(snapshot_id: str) -> SnapshotDetailResponse:
        store: SnapshotStore = app.state.snapshot_store
        snapshot = _require_snapshot(store, snapshot_id)
        return _to_snapshot_detail(snapshot)

    @app.patch(
        "/snapshots/{snapshot_id}",
        response_model=SnapshotSummaryResponse,
        tags=["snapshots"],
    )
    async def update_snapshot(
        snapshot_id: str,
        payload: UpdateSnapshotRequest,
    ) -> SnapshotSummaryResponse:
        store: SnapshotStore = app.state.snapshot_store
        try:
            updated = store.update_label(snapshot_id, payload.label)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        if updated is None:
            raise HTTPException(status_code=404, detail="Snapshot not found")
        return _to_snapshot_summary(updated)

    @app.delete(
        "/snapshots/{snapshot_id}",
        response_model=DeleteSnapshotResponse,
        tags=["snapshots"],
    )
    async def delete_snapshot(snapshot_id: str) -> DeleteSnapshotResponse:
        store: SnapshotStore = app.state.snapshot_store
        if not store.delete(snapshot_id):
            raise HTTPException(status_code=404, detail="Snapshot not found")
        return DeleteSnapshotResponse(id=snapshot_id, deleted=True)

    @app.get("/snapshots/{snapshot_id}/folded", tags=["snapshots"])
    async def export_snapshot(snapshot_id: str) -> PlainTextResponse:
        store: SnapshotStore = app.state.snapshot_store
        snapshot = _require_snapshot(store, snapshot_id)
        return PlainTextResponse(
            snapshot.folded_stacks,
            media_type="text/plain",
            headers={
                "Content-Disposition": f'attachment; filename="{snapshot.id}.folded"'
            },
        )

    @app.get(
        "/snapshots/{snapshot_id}/flamegraph",
        response_model=FlamegraphNode,
        tags=["analysis"],
    )
    async def snapshot_flamegraph(
        snapshot_id: str,
        root_name: str = Query(default="root", max_length=100),
    ) -> FlamegraphNode:
        store: SnapshotStore = app.state.snapshot_store
        snapshot = _require_snapshot(store, snapshot_id)
        tree = build_flamegraph_tree(snapshot.folded_stacks, root_name=root_name)
        return FlamegraphNode.model_validate(tree)

    @app.get(
        "/snapshots/{snapshot_id}/hotspots",
        response_model=HotspotsResponse,
        tags=["analysis"],
    )
    async def snapshot_hotspots(
        snapshot_id: str,
        limit: int = Query(default=20, ge=1, le=200),
    ) -> HotspotsResponse:
        store: SnapshotStore = app.state.snapshot_store
        snapshot = _require_snapshot(store, snapshot_id)
        summary = summarize_hotspots(snapshot.folded_stacks, limit=limit)
        return HotspotsResponse.model_validate(
            {
                "snapshot_id": snapshot.id,
                **summary,
            }
        )

    @app.get("/snapshots/{snapshot_id}/report.html", response_class=HTMLResponse, tags=["analysis"])
    async def snapshot_html_report(snapshot_id: str) -> HTMLResponse:
        store: SnapshotStore = app.state.snapshot_store
        snapshot = _require_snapshot(store, snapshot_id)
        tree = build_flamegraph_tree(snapshot.folded_stacks)
        hotspots = summarize_hotspots(snapshot.folded_stacks, limit=30)
        html_content = build_html_report(snapshot, hotspots, tree)
        return HTMLResponse(
            html_content,
            headers={
                "Content-Disposition": f'attachment; filename="tachyonpulse-{snapshot.id}.html"'
            },
        )

    @app.get(
        "/snapshots/{baseline_id}/diff/{target_id}",
        response_model=SnapshotDiffResponse,
        tags=["analysis"],
    )
    async def diff_snapshots(
        baseline_id: str,
        target_id: str,
        limit: int = Query(default=50, ge=1, le=500),
    ) -> SnapshotDiffResponse:
        store: SnapshotStore = app.state.snapshot_store
        baseline = _require_snapshot(store, baseline_id)
        target = _require_snapshot(store, target_id)
        diff = diff_folded_stacks(
            baseline.folded_stacks, target.folded_stacks, limit=limit
        )
        return SnapshotDiffResponse.model_validate(
            {
                "baseline_id": baseline.id,
                "target_id": target.id,
                "baseline_label": baseline.label,
                "target_label": target.label,
                **diff,
            }
        )

    return app


app = create_app()