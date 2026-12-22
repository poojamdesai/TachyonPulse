# TachyonPulse

TachyonPulse is an experimental Python profiling project focused on diagnosing
latency in asynchronous services. The first milestone is deliberately small:
create a repeatable asyncio workload with a known synchronous blocker, measure
its unprofiled latency, and verify the behavior with tests.

## Day 1 scope

- The benchmark core uses the Python standard library; the local HTTP target
  uses FastAPI.
- A nested async call deliberately runs a synchronous `time.sleep()` to model
  work that blocks an event loop.
- The benchmark reports request throughput and p50/p99 latency. Its output is
  a local baseline, not a production performance claim.
- No PID attachment, production inspection, or zero-overhead claim is
  implemented yet.

## Requirements

- Python 3.10 or newer for the initial asyncio workload and tests.
- Install the API and test dependencies with
  `python -m pip install -r backend/requirements.txt`.
- Python 3.15 is **not installed in the current development environment**.
  The advertised Tachyon/PID attachment workflow and its exact API therefore
  remain unverified. Confirm the API and supported platforms before making
  them a project dependency.

## Run the workload and baseline

From the repository root:

```powershell
python -m backend.app.workload --requests 100 --concurrency 10 --blocking-ms 50
```

The workload runs in-process and does not start a network service. Its
benchmark is intentionally simple: every request incurs the configured
blocking delay, making the event-loop impact reproducible.

## Run the FastAPI target

Start the local-only test target:

```powershell
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

In another terminal, check the health endpoint and trigger the known blocker:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
Invoke-RestMethod 'http://127.0.0.1:8000/block?blocking_ms=50'
Invoke-RestMethod http://127.0.0.1:8000/diagnostics/event-loop
```

The blocker duration is limited to 0–2000 ms. Keep this development target
bound to localhost; it is not intended for public or production exposure. The
diagnostics endpoint reports event-loop scheduling delays above a 20 ms
threshold and keeps the 50 most recent events with their wall-clock timestamps
and measured lag. It detects loop stalls, but does not yet identify the
coroutine or function responsible.

## Snapshot API

Create and inspect local in-memory profile snapshots:

```powershell
$snapshot = Invoke-RestMethod `
  -Method Post `
  -Uri 'http://127.0.0.1:8000/snapshots?label=Baseline'
Invoke-RestMethod "http://127.0.0.1:8000/snapshots/$($snapshot.id)"
Invoke-WebRequest "http://127.0.0.1:8000/snapshots/$($snapshot.id)/folded" `
  -OutFile "$($snapshot.id).folded"
```

Snapshots are demonstration data backed by memory; they are not generated from
real process samples and disappear when the server restarts.

## Run tests

```powershell
python -m unittest discover -s tests -v
```

## Folded-stack compilation

Raw root-to-leaf frame sequences can be converted to the folded-stack format
used by common flamegraph tools:

```python
from backend.app.analyzer.folded import compile_folded_stacks

folded = compile_folded_stacks([
    ["uvicorn", "route", "json.loads"],
    ["uvicorn", "route", "json.loads"],
])
# uvicorn;route;json.loads 2
```

## Current limitations

- The benchmark and FastAPI target are local test workloads, not a substitute
  for representative production load testing.
- Sampling a process from outside that process, reconstructing suspended
  coroutine chains, and measuring profiler overhead are future milestones.
- Test only against processes you own or are authorized to inspect. Any later
  PID attachment feature must document platform and permission requirements.
