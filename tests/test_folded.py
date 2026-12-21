import unittest

from backend.app.analyzer.folded import compile_folded_stacks


class FoldedStackTests(unittest.TestCase):
    def test_aggregates_duplicate_stacks(self) -> None:
        result = compile_folded_stacks(
            [
                ["uvicorn", "handle", "block"],
                ["uvicorn", "handle", "block"],
                ["uvicorn", "handle", "read"],
            ]
        )

        self.assertEqual(
            result,
            "uvicorn;handle;block 2\nuvicorn;handle;read 1",
        )

    def test_skips_empty_frames_and_empty_samples(self) -> None:
        result = compile_folded_stacks(
            [
                [],
                ["", "   "],
                [" uvicorn ", " block ", ""],
            ]
        )

        self.assertEqual(result, "uvicorn;block 1")

    def test_empty_profile_returns_empty_string(self) -> None:
        self.assertEqual(compile_folded_stacks([]), "")


if __name__ == "__main__":
    unittest.main()
