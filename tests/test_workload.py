import argparse
import asyncio
import unittest

from backend.app.workload import handle_request, run_benchmark


class WorkloadTests(unittest.TestCase):
    def test_request_includes_configured_synchronous_blocker(self) -> None:
        elapsed = asyncio.run(handle_request(blocking_ms=20))
        self.assertGreaterEqual(elapsed, 0.018)

    def test_benchmark_reports_latency_and_throughput(self) -> None:
        result = asyncio.run(
            run_benchmark(requests=3, concurrency=2, blocking_ms=1)
        )
        self.assertEqual(result["requests"], 3)
        self.assertEqual(result["concurrency"], 2)
        self.assertGreater(result["requests_per_second"], 0)
        self.assertGreaterEqual(result["p99_ms"], result["p50_ms"])

    def test_zero_requests_is_rejected_by_cli(self) -> None:
        from backend.app.workload import _positive_int

        with self.assertRaises(argparse.ArgumentTypeError):
            _positive_int("0")


if __name__ == "__main__":
    unittest.main()
