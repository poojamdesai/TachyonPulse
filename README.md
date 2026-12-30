# TachyonPulse

TachyonPulse is an experimental Python profiling project focused on diagnosing
latency in asynchronous services. It provides a reproducible asyncio workload,
a live event-loop stall detector with culprit stack capture, an in-process
statistical sampling profiler, flamegraph/hotspot/diff analyzers, and an
in-memory FastAPI backend.

## Architecture

- `backend/app/workload.py` — Reproducible nested asyncio workload with a
  deliberate synchronous `time.sleep()` blocker and CLI latency benchmark.
- `backend/app/profiler/` — In-process background-thread sampling profiler
  (`InProcessSamplingProfiler`) using `sys._current_frames()`, asyncio task
  stack inspection (`inspect_asyncio_tasks`), and an explicit
  `ExternalPidProfiler` stub for future Python 3.15+ / Tachyon attachment.
- `backend/app/monitoring/event_loop.py` — `EventLoopBlockerDetector` with a
  lightweight watchdog thread that captures the blocked event-loop thread's
  stack frame during stalls above the configured threshold, plus blocker
  grouping and reset support.
- `backend/app/analyzer/` — Folded-stack compilation, parsing, nested
  flamegraph JSON tree generation, hotspot ranking, profile diffing, and the
  thread-safe in-memory `SnapshotStore`.
- `backend/app/config.py` — `Settings` loaded from `TACHYONPULSE_*`
  environment variables (stall thresholds, monitor/sampling intervals, store
  limits, and CORS origins).
- `backend/app/schemas.py` — Pydantic v2 request and response models for all
  endpoints.
- `backend/app/main.py` — FastAPI app factory (`create_app`) and module-level
  `app` instance.

## Requirements

- Python 3.10 or newer (tested on Python 3.12).
- Install the API and test dependencies with:
  ```bash
  python -m pip install -r backend/requirements.txt
  ```
- Python 3.15 is **not installed in the current development environment**.
  External PID / Tachyon attachment therefore remains unimplemented and
  unverified; `GET /profiler/capabilities` reports this status honestly.

## Run the workload benchmark CLI

From the repository root:

```bash
python -m backend.app.workload --requests 100 --concurrency 10 --blocking-ms 50
```

## Run the FastAPI backend

Start the local-only server:

```bash
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

Interactive OpenAPI docs are available at `http://127.0.0.1:8000/docs`. Keep
this development target bound to localhost; it is not intended for public or
production exposure.

### Environment configuration

All settings are optional and read from `TACHYONPULSE_*` environment variables:

| Variable | Default | Purpose |
| --- | --- | --- |
| `TACHYONPULSE_STALL_THRESHOLD_MS` | `20` | Minimum scheduling lag recorded as a stall |
| `TACHYONPULSE_MONITOR_INTERVAL_MS` | `5` | Event-loop monitor tick interval |
| `TACHYONPULSE_MAX_STALL_EVENTS` | `50` | Maximum recent stall events retained in memory |
| `TACHYONPULSE_CAPTURE_STALL_STACKS` | `true` | Capture culprit stack trace via watchdog during stalls |
| `TACHYONPULSE_MAX_SNAPSHOTS` | `100` | Maximum snapshots retained in memory |
| `TACHYONPULSE_SAMPLING_INTERVAL_MS` | `10` | Default profiler sampling interval |
| `TACHYONPULSE_MAX_SAMPLES` | `20000` | Default maximum buffered samples per session |
| `TACHYONPULSE_CORS_ORIGINS` | `localhost:3000,127.0.0.1:3000,localhost:5173,127.0.0.1:5173` | Comma-separated allowed CORS origins |

## API endpoints

### Workload & benchmarks
- `GET /` / `GET /dashboard` — Live APM Dashboard UI (real-time blocker alerts, interactive flamegraph with search filter, differential analysis, and report exports).
- `GET /health` — Health check (`{"status": "ok"}`).
- `GET /block?blocking_ms=50` — Trigger a deliberate synchronous blocker (0–2000 ms).
- `GET /cpu-spike?duration_ms=50` — Trigger a deliberate synchronous CPU-bound spike (0–2000 ms).
- `POST /benchmark` — Run a concurrent in-process benchmark (`profile: true` automatically captures a snapshot).
- `WS /ws/live` & `GET /stream/live` — Live 2-second telemetry streams (event-loop blocker alerts, profiler status, snapshot/task counts).

### Event-loop diagnostics
- `GET /diagnostics/event-loop` — Stall counters, recent stall events (including captured `top_frame` and `stack` when available), and `top_blockers` summary.
- `POST /diagnostics/event-loop/reset` — Clear stall metrics and history.

### Profiler control & live tasks
- `GET /profiler/capabilities` — Runtime Python version, active backend, and external PID support status.
- `GET /profiler/status` — Current sampling session status.
- `POST /profiler/start` — Start continuous in-process sampling of the event-loop thread.
- `POST /profiler/stop?save_snapshot=true` — Stop sampling and optionally store the capture as a snapshot.
- `POST /profiler/capture` — Run a bounded non-blocking timed capture and return the saved snapshot.
- `GET /profiler/tasks` — Inspect live `asyncio` tasks and their current coroutine stacks.

### Snapshots & analysis (in-memory)
- `POST /snapshots` — Create a snapshot from explicit JSON `folded_stacks`/`samples`, active profiler samples, recent stall stacks, or fallback demo data when nothing has been captured yet. The response `source` field indicates which source was used (`custom`, `profiler`, `stall_history`, or `demo`).
- `GET /snapshots` — List snapshot summaries (newest first).
- `GET /snapshots/{snapshot_id}` — Fetch full snapshot detail including folded stacks and metadata.
- `PATCH /snapshots/{snapshot_id}` — Rename a snapshot.
- `DELETE /snapshots/{snapshot_id}` — Delete a snapshot.
- `GET /snapshots/{snapshot_id}/folded` — Export raw folded-stack text download.
- `GET /snapshots/{snapshot_id}/flamegraph` — Nested JSON tree (`name`, `value`, `self_value`, `children`) for flamegraph UI rendering.
- `GET /snapshots/{snapshot_id}/hotspots?limit=20` — Top frames ranked by self and inclusive sample counts/percentages.
- `GET /snapshots/{snapshot_id}/report.html` — Export a self-contained interactive HTML performance report.
- `GET /snapshots/{baseline_id}/diff/{target_id}` — Compare two snapshots by stack and leaf-frame deltas.

## Run tests

```bash
python -m compileall -q backend tests
python -m unittest discover -s tests -v
```

## Current limitations

- Snapshots and stall history are stored **in memory** and are cleared when the
  server restarts.
- In-process sampling uses `sys._current_frames()` on the event-loop thread, so
  it adds small background-thread overhead and observes Python frames (C
  builtins such as `time.sleep` appear under their Python caller frame).
- Out-of-process PID attachment, zero-overhead claims, and Python 3.15 Tachyon
  integration are not implemented yet. Test only against processes you own or
  are authorized to inspect.
