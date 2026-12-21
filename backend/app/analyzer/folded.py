"""Aggregate raw stack samples into flamegraph folded-stack lines."""

from collections import Counter
from collections.abc import Iterable, Sequence


def compile_folded_stacks(
    samples: Iterable[Sequence[str]],
) -> str:
    """Return flamegraph-compatible folded stacks, sorted by stack and count."""
    counts: Counter[str] = Counter()

    for sample in samples:
        frames = [
            frame.strip()
            for frame in sample
            if isinstance(frame, str) and frame.strip()
        ]
        if frames:
            counts[";".join(frames)] += 1

    return "\n".join(
        f"{stack} {counts[stack]}"
        for stack in sorted(counts, key=lambda value: (-counts[value], value))
    )

