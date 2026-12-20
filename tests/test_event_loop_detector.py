import asyncio
import time
import unittest

from backend.app.monitoring.event_loop import EventLoopBlockerDetector


class EventLoopBlockerDetectorTests(unittest.TestCase):
    def test_detects_blocking_work_above_threshold(self) -> None:
        detector = EventLoopBlockerDetector(threshold_ms=10, interval_ms=2)

        async def run_detector() -> None:
            monitor_task = asyncio.create_task(detector.monitor())
            await asyncio.sleep(0)
            time.sleep(0.04)
            await asyncio.sleep(0.005)
            monitor_task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await monitor_task

        asyncio.run(run_detector())

        self.assertGreaterEqual(detector.event_count, 1)
        self.assertGreaterEqual(detector.last_blocker_ms, 10)
        self.assertGreaterEqual(detector.max_blocker_ms, detector.last_blocker_ms)
        self.assertTrue(detector.recent_events)
        self.assertGreaterEqual(
            detector.recent_events[-1]["lag_ms"], detector.threshold_seconds * 1000
        )
        self.assertGreater(detector.recent_events[-1]["timestamp"], 0)

    def test_rejects_non_positive_threshold_or_interval(self) -> None:
        with self.assertRaises(ValueError):
            EventLoopBlockerDetector(threshold_ms=0)
        with self.assertRaises(ValueError):
            EventLoopBlockerDetector(interval_ms=0)


if __name__ == "__main__":
    unittest.main()
