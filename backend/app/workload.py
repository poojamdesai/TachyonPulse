"""Reproducible asyncio workload and unprofiled latency baseline."""

import argparse
import asyncio
import json
import math
import platform
import time
from typing import Sequence


async def _decode_payload(blocking_ms: float) -> None:
    time.sleep(blocking_ms / 1000)
    json.loads('{"status": "ok"}')


async def _service_call(blocking_ms: float) -> None:
    await _decode_payload(blocking_ms)


async def _route_handler(blocking_ms: float) -> None:
    await _service_call(blocking_ms)


async def handle_request(blocking_ms: float = 50) -> float:
    """Run one nested async request and return its elapsed time in seconds."""
    started = time.perf_counter()
    await _route_handler(blocking_ms)
    return time.perf_counter() - started


def _cpu_spin(duration_ms: float) -> float:
    """Run synchronous CPU-bound math work on the calling thread."""
    deadline = time.perf_counter() + (duration_ms / 1000.0)
    acc = 0.0
    counter = 1
    while time.perf_counter() < deadline:
        acc += math.sqrt(counter) * math.sin(counter)
        counter += 1
    return acc


async def run_cpu_spike(duration_ms: float = 50) -> float:
    """Trigger a deliberate synchronous CPU spike on the event loop."""
    started = time.perf_counter()
    _cpu_spin(duration_ms)
    return time.perf_counter() - started


async def run_benchmark(
    requests: int, concurrency: int, blocking_ms: float
) -> dict[str, int | float | str]:
    """Run concurrent simulated requests and return latency/throughput metrics."""
    semaphore = asyncio.Semaphore(concurrency)

    async def run_one() -> float:
        queued_at = time.perf_counter()
        async with semaphore:
            await handle_request(blocking_ms)
        return time.perf_counter() - queued_at

    started = time.perf_counter()
    latencies = await asyncio.gather(*(run_one() for _ in range(requests)))
    elapsed = time.perf_counter() - started
    sorted_latencies = sorted(latencies)

    def percentile(value: float) -> float:
        index = max(0, math.ceil(value * len(sorted_latencies)) - 1)
        return sorted_latencies[index] * 1000

    return {
        "python_version": platform.python_version(),
        "requests": requests,
        "concurrency": concurrency,
        "blocking_ms": blocking_ms,
        "elapsed_seconds": elapsed,
        "requests_per_second": requests / elapsed,
        "p50_ms": percentile(0.50),
        "p99_ms": percentile(0.99),
    }


def _positive_int(value: str) -> int:
    parsed = int(value)
    if parsed <= 0:
        raise argparse.ArgumentTypeError("must be greater than zero")
    return parsed


def _non_negative_float(value: str) -> float:
    parsed = float(value)
    if not math.isfinite(parsed) or parsed < 0:
        raise argparse.ArgumentTypeError("must be a finite number at least zero")
    return parsed


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--requests", type=_positive_int, default=100)
    parser.add_argument("--concurrency", type=_positive_int, default=10)
    parser.add_argument("--blocking-ms", type=_non_negative_float, default=50)
    args = parser.parse_args(argv)
    result = asyncio.run(
        run_benchmark(args.requests, args.concurrency, args.blocking_ms)
    )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
