import argparse
import asyncio
import unittest

from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.workload import handle_request, run_benchmark


client = TestClient(app)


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

    def test_fastapi_health_endpoint(self) -> None:
        response = client.get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})

    def test_fastapi_block_endpoint_reports_delay(self) -> None:
        response = client.get("/block", params={"blocking_ms": 20})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["blocking_ms"], 20)
        self.assertGreaterEqual(response.json()["elapsed_ms"], 20)

    def test_fastapi_block_endpoint_rejects_out_of_range_delay(self) -> None:
        for blocking_ms in (-1, 2001):
            with self.subTest(blocking_ms=blocking_ms):
                response = client.get(
                    "/block", params={"blocking_ms": blocking_ms}
                )
                self.assertEqual(response.status_code, 422)

    def test_fastapi_diagnostics_reports_blocking_endpoint_stall(self) -> None:
        with TestClient(app) as lifespan_client:
            response = lifespan_client.get(
                "/block", params={"blocking_ms": 50}
            )
            self.assertEqual(response.status_code, 200)

            diagnostics = lifespan_client.get("/diagnostics/event-loop")

        self.assertEqual(diagnostics.status_code, 200)
        self.assertGreaterEqual(diagnostics.json()["event_count"], 1)
        self.assertGreaterEqual(diagnostics.json()["last_blocker_ms"], 20)
        recent_events = diagnostics.json()["recent_events"]
        self.assertTrue(recent_events)
        self.assertIn("timestamp", recent_events[-1])
        self.assertIn("lag_ms", recent_events[-1])

    def test_snapshot_api_create_get_list_and_export(self) -> None:
        with TestClient(app) as lifespan_client:
            created = lifespan_client.post(
                "/snapshots", params={"label": "Baseline"}
            )
            self.assertEqual(created.status_code, 200)
            snapshot_id = created.json()["id"]

            listed = lifespan_client.get("/snapshots")
            self.assertEqual(listed.status_code, 200)
            self.assertEqual(listed.json()[0]["label"], "Baseline")

            fetched = lifespan_client.get(f"/snapshots/{snapshot_id}")
            self.assertEqual(fetched.status_code, 200)
            self.assertIn("time.sleep", fetched.json()["folded_stacks"])

            exported = lifespan_client.get(
                f"/snapshots/{snapshot_id}/folded"
            )
            self.assertEqual(exported.status_code, 200)
            self.assertIn("Content-Disposition", exported.headers)

            missing = lifespan_client.get("/snapshots/not-found")
            self.assertEqual(missing.status_code, 404)


if __name__ == "__main__":
    unittest.main()
