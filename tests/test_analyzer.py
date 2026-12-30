import unittest

from backend.app.analyzer import (
    SnapshotStore,
    build_flamegraph_tree,
    build_html_report,
    compile_folded_stacks,
    count_samples,
    diff_folded_stacks,
    parse_folded_stacks,
    summarize_hotspots,
)


class AnalyzerTests(unittest.TestCase):
    def test_parse_and_count_folded_stacks_ignores_invalid_lines(self) -> None:
        text = "\n".join(
            [
                "# comment",
                "main;handler;sleep 3",
                "main;handler;sleep 2",
                "main;health 1",
                "malformed_line",
                "bad;count nope",
                "zero;count 0",
                "",
            ]
        )
        parsed = parse_folded_stacks(text)
        self.assertEqual(parsed[("main", "handler", "sleep")], 5)
        self.assertEqual(parsed[("main", "health")], 1)
        self.assertEqual(count_samples(text), 6)

    def test_build_flamegraph_tree_accumulates_inclusive_and_self_counts(self) -> None:
        folded = compile_folded_stacks(
            [
                ["uvicorn", "route", "sleep"],
                ["uvicorn", "route", "sleep"],
                ["uvicorn", "route"],
            ]
        )
        tree = build_flamegraph_tree(folded, root_name="all")
        self.assertEqual(tree["name"], "all")
        self.assertEqual(tree["value"], 3)
        self.assertEqual(tree["self_value"], 0)

        uvicorn = tree["children"][0]
        self.assertEqual(uvicorn["name"], "uvicorn")
        self.assertEqual(uvicorn["value"], 3)

        route = uvicorn["children"][0]
        self.assertEqual(route["name"], "route")
        self.assertEqual(route["value"], 3)
        self.assertEqual(route["self_value"], 1)

        sleep = route["children"][0]
        self.assertEqual(sleep["name"], "sleep")
        self.assertEqual(sleep["value"], 2)
        self.assertEqual(sleep["self_value"], 2)

    def test_summarize_hotspots_ranks_by_self_and_inclusive_counts(self) -> None:
        folded = "main;svc;sleep 3\nmain;svc;parse 1"
        summary = summarize_hotspots(folded, limit=3)
        self.assertEqual(summary["total_samples"], 4)
        self.assertEqual(summary["unique_stacks"], 2)
        self.assertEqual(summary["hotspots"][0]["frame"], "sleep")
        self.assertEqual(summary["hotspots"][0]["self_count"], 3)
        self.assertAlmostEqual(summary["hotspots"][0]["self_pct"], 75.0)
        self.assertEqual(summary["hotspots"][1]["frame"], "parse")
        self.assertEqual(summary["hotspots"][2]["frame"], "main")
        self.assertEqual(summary["hotspots"][2]["total_count"], 4)

    def test_diff_folded_stacks_reports_stack_and_frame_deltas(self) -> None:
        baseline = "main;sleep 4\nmain;health 1"
        target = "main;sleep 1\nmain;health 1\nmain;async_io 2"
        diff = diff_folded_stacks(baseline, target)
        self.assertEqual(diff["baseline_total"], 5)
        self.assertEqual(diff["target_total"], 4)
        self.assertEqual(diff["delta_total"], -1)

        stack_map = {item["stack"]: item for item in diff["stack_deltas"]}
        self.assertEqual(stack_map["main;sleep"]["delta"], -3)
        self.assertAlmostEqual(stack_map["main;sleep"]["delta_pct"], -75.0)
        self.assertEqual(stack_map["main;async_io"]["delta"], 2)
        self.assertIsNone(stack_map["main;async_io"]["delta_pct"])

        frame_map = {item["frame"]: item for item in diff["frame_deltas"]}
        self.assertEqual(frame_map["sleep"]["delta"], -3)
        self.assertEqual(frame_map["async_io"]["delta"], 2)

    def test_snapshot_store_crud_and_eviction(self) -> None:
        store = SnapshotStore(max_snapshots=2)
        first = store.create("First", "a;b 2", source="profiler")
        second = store.create("Second", "a;c 1", source="custom")
        self.assertEqual(first.sample_count, 2)
        self.assertEqual(store.count(), 2)

        updated = store.update_label(second.id, "Renamed Second")
        self.assertIsNotNone(updated)
        self.assertEqual(updated.label, "Renamed Second")

        third = store.create("Third", "a;d 1")
        self.assertEqual(store.count(), 2)
        self.assertIsNone(store.get(first.id))
        self.assertIsNotNone(store.get(third.id))

        self.assertTrue(store.delete(second.id))
        self.assertFalse(store.delete(second.id))
        self.assertEqual(store.clear(), 1)
        self.assertEqual(store.count(), 0)

        with self.assertRaises(ValueError):
            SnapshotStore(max_snapshots=0)
        with self.assertRaises(ValueError):
            store.update_label(third.id, "   ")

    def test_build_html_report_renders_escaped_metadata_and_hotspots(self) -> None:
        store = SnapshotStore()
        snap = store.create(
            "Report <Test>",
            "main;_decode_payload 3\nmain;health 1",
            source="profiler",
            duration_ms=120.5,
            sampling_interval_ms=5.0,
        )
        tree = build_flamegraph_tree(snap.folded_stacks)
        hotspots = summarize_hotspots(snap.folded_stacks)
        report = build_html_report(snap, hotspots, tree)
        self.assertIn("TachyonPulse Performance Report: Report &lt;Test&gt;", report)
        self.assertIn("_decode_payload", report)
        self.assertIn("120.5 ms", report)
        self.assertIn("5.0 ms", report)


if __name__ == "__main__":
    unittest.main()
