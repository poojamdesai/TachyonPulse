"""Pydantic request and response schemas for the TachyonPulse FastAPI backend."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class HealthResponse(BaseModel):
    status: str = "ok"


class BlockResponse(BaseModel):
    blocking_ms: float
    elapsed_ms: float


class StallEvent(BaseModel):
    timestamp: float
    lag_ms: float
    top_frame: str | None = None
    stack: list[str] | None = None


class BlockerSummary(BaseModel):
    top_frame: str
    count: int
    total_lag_ms: float
    max_lag_ms: float
    avg_lag_ms: float
    sample_stack: list[str] = Field(default_factory=list)


class EventLoopDiagnosticsResponse(BaseModel):
    threshold_ms: float
    event_count: int
    last_blocker_ms: float
    max_blocker_ms: float
    recent_events: list[StallEvent]
    top_blockers: list[BlockerSummary] = Field(default_factory=list)


class DiagnosticsResetResponse(BaseModel):
    status: str = "reset"
    event_count: int = 0


class ProfilerStartRequest(BaseModel):
    interval_ms: float = Field(default=10.0, ge=1.0, le=1000.0)
    max_samples: int = Field(default=20_000, ge=1, le=200_000)
    label: str | None = Field(default=None, max_length=100)
    include_locations: bool = False


class ProfilerCaptureRequest(BaseModel):
    duration_ms: float = Field(default=250.0, ge=10.0, le=10_000.0)
    interval_ms: float = Field(default=10.0, ge=1.0, le=1000.0)
    label: str = Field(default="Captured profile", max_length=100)
    include_locations: bool = False


class ProfilerStatusResponse(BaseModel):
    running: bool
    backend: str
    target_thread_id: int | None
    interval_ms: float | None
    sample_count: int
    dropped_samples: int
    elapsed_ms: float
    label: str | None
    include_locations: bool = False


class SnapshotCreatedResponse(BaseModel):
    id: str
    created_at: float
    label: str
    sample_count: int = 0
    source: str = "manual"
    duration_ms: float | None = None


class ProfilerStopResponse(BaseModel):
    status: ProfilerStatusResponse
    sample_count: int
    dropped_samples: int
    duration_ms: float
    folded_stacks: str
    snapshot: SnapshotCreatedResponse | None = None


class ProfilerCapabilitiesResponse(BaseModel):
    python_version: str
    platform: str
    active_backend: str
    available_backends: list[str]
    external_pid_supported: bool
    external_pid_reason: str
    requirements_note: str


class TaskInfo(BaseModel):
    name: str
    state: str
    coroutine: str | None = None
    stack: list[str] = Field(default_factory=list)


class TasksResponse(BaseModel):
    task_count: int
    tasks: list[TaskInfo]


class CreateSnapshotRequest(BaseModel):
    label: str | None = Field(default=None, max_length=100)
    folded_stacks: str | None = None
    samples: list[list[str]] | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class UpdateSnapshotRequest(BaseModel):
    label: str = Field(min_length=1, max_length=100)


class SnapshotSummaryResponse(BaseModel):
    id: str
    created_at: float
    label: str
    sample_count: int = 0
    source: str = "manual"
    duration_ms: float | None = None


class SnapshotDetailResponse(SnapshotSummaryResponse):
    folded_stacks: str
    sampling_interval_ms: float | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class DeleteSnapshotResponse(BaseModel):
    id: str
    deleted: bool = True


class FlamegraphNode(BaseModel):
    name: str
    value: int
    self_value: int
    children: list["FlamegraphNode"] = Field(default_factory=list)


class HotspotEntry(BaseModel):
    frame: str
    self_count: int
    self_pct: float
    total_count: int
    total_pct: float


class HotspotsResponse(BaseModel):
    snapshot_id: str
    total_samples: int
    unique_stacks: int
    hotspots: list[HotspotEntry]


class StackDelta(BaseModel):
    stack: str
    baseline_count: int
    target_count: int
    delta: int
    delta_pct: float | None = None


class FrameDelta(BaseModel):
    frame: str
    baseline_self_count: int
    target_self_count: int
    delta: int


class SnapshotDiffResponse(BaseModel):
    baseline_id: str
    target_id: str
    baseline_label: str
    target_label: str
    baseline_total: int
    target_total: int
    delta_total: int
    stack_deltas: list[StackDelta]
    frame_deltas: list[FrameDelta]


class BenchmarkRequest(BaseModel):
    requests: int = Field(default=20, ge=1, le=500)
    concurrency: int = Field(default=5, ge=1, le=100)
    blocking_ms: float = Field(default=10.0, ge=0.0, le=500.0)
    profile: bool = False
    sampling_interval_ms: float = Field(default=5.0, ge=1.0, le=1000.0)
    label: str | None = Field(default=None, max_length=100)


class BenchmarkResponse(BaseModel):
    python_version: str
    requests: int
    concurrency: int
    blocking_ms: float
    elapsed_seconds: float
    requests_per_second: float
    p50_ms: float
    p99_ms: float
    snapshot: SnapshotCreatedResponse | None = None


class SpeedscopeFrame(BaseModel):
    name: str


class SpeedscopeShared(BaseModel):
    frames: list[SpeedscopeFrame] = Field(default_factory=list)


class SpeedscopeSampledProfile(BaseModel):
    type: str = "sampled"
    name: str
    unit: str
    startValue: float = 0.0
    endValue: float
    samples: list[list[int]] = Field(default_factory=list)
    weights: list[float] = Field(default_factory=list)


class SpeedscopeExportResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    schema_url: str = Field(
        default="https://www.speedscope.app/file-format-schema.json",
        alias="$schema",
    )
    exporter: str = "TachyonPulse"
    name: str
    activeProfileIndex: int = 0
    shared: SpeedscopeShared
    profiles: list[SpeedscopeSampledProfile]
