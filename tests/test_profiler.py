import asyncio
import time
import unittest

from backend.app.profiler import (
    ExternalPidProfiler,
    InProcessSamplingProfiler,
    UnsupportedProfilerError,
    extract_thread_stack,
    get_profiler_capabilities,
    inspect_asyncio_tasks,
)
from backend.app.profiler.base import _sanitize_frame_part


class ProfilerTests(unittest.TestCase):
    def test_sanitize_frame_part_removes_folded_delimiter(self) -> None:
        self.assertEqual(_sanitize_frame_part("mod;func\nline\r "), "mod:func line")

    def test_extract_thread_stack_returns_root_to_leaf_frames(self) -> None:
        frames = extract_thread_stack()
        self.assertTrue(frames)
        self.assertIn(
            "test_extract_thread_stack_returns_root_to_leaf_frames",
            frames[-2],
        )

    def test_extract_thread_stack_missing_thread_returns_empty(self) -> None:
        self.assertEqual(extract_thread_stack(thread_id=-999999), [])

    def test_sampler_captures_real_samples_and_enforces_state(self) -> None:
        profiler = InProcessSamplingProfiler(default_interval_ms=2, default_max_samples=5)

        with self.assertRaises(RuntimeError):
            profiler.stop()

        started = profiler.start(label="Unit test capture")
        self.assertTrue(started.running)
        self.assertEqual(started.label, "Unit test capture")

        with self.assertRaises(RuntimeError):
            profiler.start()

        time.sleep(0.04)
        result = profiler.stop()
        self.assertFalse(profiler.status().running)
        self.assertGreaterEqual(result.sample_count, 1)
        self.assertLessEqual(result.sample_count, 5)
        self.assertTrue(result.folded_stacks)
        self.assertGreater(result.duration_ms, 0)
        self.assertEqual(profiler.clear(), result.sample_count)
        self.assertEqual(profiler.get_samples(), [])

    def test_capture_sync_and_async_return_folded_profiles(self) -> None:
        profiler = InProcessSamplingProfiler(default_interval_ms=2)

        sync_result = profiler.capture_sync(duration_ms=25, label="sync")
        self.assertGreaterEqual(sync_result.sample_count, 1)
        self.assertIn("capture_sync", sync_result.folded_stacks)

        async def run_async_capture() -> None:
            result = await profiler.capture_async(duration_ms=25, label="async")
            self.assertGreaterEqual(result.sample_count, 1)
            self.assertTrue(result.folded_stacks)

        asyncio.run(run_async_capture())

    def test_inspect_asyncio_tasks_lists_current_task(self) -> None:
        async def sample_task() -> list[dict[str, object]]:
            return inspect_asyncio_tasks()

        tasks = asyncio.run(sample_task())
        self.assertGreaterEqual(len(tasks), 1)
        self.assertTrue(any(task["state"] == "pending" for task in tasks))
        self.assertTrue(any("sample_task" in str(task["coroutine"]) for task in tasks))

    def test_external_pid_profiler_reports_unverified_status_honestly(self) -> None:
        capabilities = get_profiler_capabilities()
        self.assertEqual(capabilities["active_backend"], "in_process_sampling")
        self.assertIn("in_process_sampling", capabilities["available_backends"])
        self.assertFalse(capabilities["external_pid_supported"])

        with self.assertRaises(UnsupportedProfilerError):
            ExternalPidProfiler().attach(12345)


if __name__ == "__main__":
    unittest.main()
