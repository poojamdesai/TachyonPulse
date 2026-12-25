"""Stack analysis and in-memory snapshot management for TachyonPulse."""

from backend.app.analyzer.folded import (
    build_flamegraph_tree,
    build_speedscope_profile,
    compile_folded_stacks,
    count_samples,
    diff_folded_stacks,
    parse_folded_stacks,
    summarize_hotspots,
)
from backend.app.analyzer.snapshot import ProfileSnapshot, SnapshotStore

__all__ = [
    "ProfileSnapshot",
    "SnapshotStore",
    "build_flamegraph_tree",
    "build_speedscope_profile",
    "compile_folded_stacks",
    "count_samples",
    "diff_folded_stacks",
    "parse_folded_stacks",
    "summarize_hotspots",
]
