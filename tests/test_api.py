import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.main import create_app


class BackendApiTests(unittest.TestCase):
    def _client(self) -> TestClient:
        settings = Settings(
            stall_threshold_ms=15.0,
            monitor_interval_ms=3.0,
            capture_stall_stacks=True,
            default_sampling_interval_ms=2.0,
        )
        return TestClient(create_app(settings))

    def test_settings_from_env_parses_values_and_rejects_invalid(self) -> None:
        env = {
            "TACHYONPULSE_STALL_THRESHOLD_MS": "30",
            "TACHYONPULSE_MAX_SNAPSHOTS": "25",
            "TACHYONPULSE_CAPTURE_STALL_STACKS": "false",
            "TACHYONPULSE_CORS_ORIGINS": "http://localhost:4000, http://127.0.0.1:4000",
        }
        with patch.dict(os.environ, env, clear=False):
            settings = Settings.from_env()
        self.assertEqual(settings.stall_threshold_ms, 30.0)
        self.assertEqual(settings.max_snapshots, 25)
        self.assertFalse(settings.capture_stall_stacks)
        self.assertEqual(
            settings.cors_origins, ("http://localhost:4000", "http://127.0.0.1:4000")
        )

        with patch.dict(os.environ, {"TACHYONPULSE_CAPTURE_STALL_STACKS": "maybe"}):
            with self.assertRaises(ValueError):
                Settings.from_env()

    def test_diagnostics_captures_culprit_stack_and_resets(self) -> None:
        with self._client() as client:
            resp = client.get("/block", params={"blocking_ms": 60})
            self.assertEqual(resp.status_code, 200)

            diag = client.get("/diagnostics/event-loop")
            self.assertEqual(diag.status_code, 200)
            body = diag.json()
            self.assertGreaterEqual(body["event_count"], 1)

            events_with_stack = [e for e in body["recent_events"] if e.get("stack")]
            self.assertTrue(events_with_stack, f"Expected culprit stack in {body}")
            self.assertTrue(
                any("_decode_payload" in frame for frame in events_with_stack[-1]["stack"])
            )
            self.assertTrue(body["top_blockers"])

            reset = client.post("/diagnostics/event-loop/reset")
            self.assertEqual(reset.status_code, 200)
            self.assertEqual(reset.json()["event_count"], 0)

            diag_after = client.get("/diagnostics/event-loop")
            self.assertEqual(diag_after.json()["event_count"], 0)
            self.assertEqual(diag_after.json()["top_blockers"], [])

    def test_profiler_lifecycle_capture_capabilities_and_tasks(self) -> None:
        with self._client() as client:
            caps = client.get("/profiler/capabilities")
            self.assertEqual(caps.status_code, 200)
            self.assertFalse(caps.json()["external_pid_supported"])

            idle_stop = client.post("/profiler/stop")
            self.assertEqual(idle_stop.status_code, 409)

            started = client.post(
                "/profiler/start",
                json={"interval_ms": 2, "max_samples": 500, "label": "Live session"},
            )
            self.assertEqual(started.status_code, 200)
            self.assertTrue(started.json()["running"])

            conflict = client.post("/profiler/start", json={"interval_ms": 2})
            self.assertEqual(conflict.status_code, 409)

            client.get("/block", params={"blocking_ms": 25})
            status = client.get("/profiler/status")
            self.assertEqual(status.status_code, 200)
            self.assertGreaterEqual(status.json()["sample_count"], 1)

            stopped = client.post("/profiler/stop", params={"save_snapshot": True})
            self.assertEqual(stopped.status_code, 200)
            self.assertFalse(stopped.json()["status"]["running"])
            self.assertIsNotNone(stopped.json()["snapshot"])
            self.assertEqual(stopped.json()["snapshot"]["source"], "profiler")

            captured = client.post(
                "/profiler/capture",
                json={"duration_ms": 30, "interval_ms": 2, "label": "One-shot"},
            )
            self.assertEqual(captured.status_code, 200)
            self.assertEqual(captured.json()["source"], "profiler")
            self.assertGreaterEqual(captured.json()["sample_count"], 1)

            tasks = client.get("/profiler/tasks")
            self.assertEqual(tasks.status_code, 200)
            self.assertGreaterEqual(tasks.json()["task_count"], 1)

    def test_snapshot_crud_analysis_and_diff_endpoints(self) -> None:
        with self._client() as client:
            base = client.post(
                "/snapshots",
                json={
                    "label": "Before",
                    "samples": [
                        ["app", "route", "sleep"],
                        ["app", "route", "sleep"],
                        ["app", "route", "sleep"],
                        ["app", "health"],
                    ],
                },
            )
            self.assertEqual(base.status_code, 200)
            base_id = base.json()["id"]
            self.assertEqual(base.json()["source"], "custom")
            self.assertEqual(base.json()["sample_count"], 4)

            after = client.post(
                "/snapshots",
                json={
                    "label": "After",
                    "folded_stacks": "app;route;sleep 1\napp;health 1\napp;io 2",
                },
            )
            self.assertEqual(after.status_code, 200)
            after_id = after.json()["id"]

            renamed = client.patch(
                f"/snapshots/{base_id}", json={"label": "Baseline v2"}
            )
            self.assertEqual(renamed.status_code, 200)
            self.assertEqual(renamed.json()["label"], "Baseline v2")

            tree = client.get(f"/snapshots/{base_id}/flamegraph")
            self.assertEqual(tree.status_code, 200)
            self.assertEqual(tree.json()["value"], 4)
            self.assertEqual(tree.json()["children"][0]["name"], "app")

            hotspots = client.get(f"/snapshots/{base_id}/hotspots", params={"limit": 5})
            self.assertEqual(hotspots.status_code, 200)
            self.assertEqual(hotspots.json()["hotspots"][0]["frame"], "sleep")
            self.assertEqual(hotspots.json()["hotspots"][0]["self_count"], 3)

            diff = client.get(f"/snapshots/{base_id}/diff/{after_id}")
            self.assertEqual(diff.status_code, 200)
            self.assertEqual(diff.json()["baseline_total"], 4)
            self.assertEqual(diff.json()["target_total"], 4)
            self.assertEqual(diff.json()["delta_total"], 0)
            self.assertEqual(diff.json()["baseline_label"], "Baseline v2")

            deleted = client.delete(f"/snapshots/{after_id}")
            self.assertEqual(deleted.status_code, 200)
            self.assertTrue(deleted.json()["deleted"])
            self.assertEqual(client.get(f"/snapshots/{after_id}").status_code, 404)
            self.assertEqual(client.delete(f"/snapshots/{after_id}").status_code, 404)

    def test_snapshot_falls_back_to_stall_history_when_available(self) -> None:
        with self._client() as client:
            client.get("/block", params={"blocking_ms": 60})
            snap = client.post("/snapshots", params={"label": "From stalls"})
            self.assertEqual(snap.status_code, 200)
            self.assertEqual(snap.json()["source"], "stall_history")

    def test_benchmark_endpoint_with_optional_profiling(self) -> None:
        with self._client() as client:
            plain = client.post(
                "/benchmark",
                json={"requests": 3, "concurrency": 2, "blocking_ms": 1, "profile": False},
            )
            self.assertEqual(plain.status_code, 200)
            self.assertIsNone(plain.json()["snapshot"])

            profiled = client.post(
                "/benchmark",
                json={
                    "requests": 3,
                    "concurrency": 2,
                    "blocking_ms": 10,
                    "profile": True,
                    "sampling_interval_ms": 2,
                    "label": "Bench capture",
                },
            )
            self.assertEqual(profiled.status_code, 200)
            snap = profiled.json()["snapshot"]
            self.assertIsNotNone(snap)
            self.assertEqual(snap["source"], "benchmark")
            self.assertEqual(snap["label"], "Bench capture")

            report = client.get(f"/snapshots/{snap['id']}/report.html")
            self.assertEqual(report.status_code, 200)
            self.assertIn("text/html", report.headers["content-type"])
            self.assertIn("TachyonPulse Performance Report: Bench capture", report.text)

    def test_dashboard_cpu_spike_and_live_websocket_stream(self) -> None:
        with self._client() as client:
            home = client.get("/")
            self.assertEqual(home.status_code, 200)
            self.assertIn("TachyonPulse Live APM Dashboard", home.text)

            dash = client.get("/dashboard")
            self.assertEqual(dash.status_code, 200)

            spike = client.get("/cpu-spike", params={"duration_ms": 25})
            self.assertEqual(spike.status_code, 200)
            self.assertGreaterEqual(spike.json()["elapsed_ms"], 15.0)

            with client.websocket_connect("/ws/live?interval_s=0.2") as ws:
                telemetry = ws.receive_json()
                self.assertIn("event_loop", telemetry)
                self.assertIn("profiler", telemetry)
                self.assertIn("snapshot_count", telemetry)
                self.assertIn("task_count", telemetry)


if __name__ == "__main__":
    unittest.main()
