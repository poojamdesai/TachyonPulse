# TachyonPulse

TachyonPulse is an experimental Python profiling project focused on diagnosing
latency in asynchronous services. The first milestone is deliberately small:
create a repeatable asyncio workload with a known synchronous blocker, measure
its unprofiled latency, and verify the behavior with tests.

## Day 1 scope

- The workload and benchmark use only the Python standard library.
- A nested async call deliberately runs a synchronous `time.sleep()` to model
  work that blocks an event loop.
- The benchmark reports request throughput and p50/p99 latency. Its output is
  a local baseline, not a production performance claim.
- No PID attachment, production inspection, or zero-overhead claim is
  implemented yet.

## Requirements

- Python 3.10 or newer for the initial asyncio workload and tests.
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

## Run tests

```powershell
python -m unittest discover -s tests -v
```

## Current limitations

- The benchmark is a local asyncio simulation, not a FastAPI service or a
  substitute for a representative production load test.
- Sampling a process from outside that process, reconstructing suspended
  coroutine chains, and measuring profiler overhead are future milestones.
- Test only against processes you own or are authorized to inspect. Any later
  PID attachment feature must document platform and permission requirements.
