"""Aggregate, parse, summarize, and diff flamegraph folded-stack profiles."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Sequence
from typing import Any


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


def parse_folded_stacks(folded_stacks: str) -> dict[tuple[str, ...], int]:
    """Parse folded-stack text into a mapping of ``(frame, ...) -> sample count``."""
    counts: Counter[tuple[str, ...]] = Counter()
    for raw_line in folded_stacks.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.rsplit(" ", 1)
        if len(parts) != 2:
            continue
        stack_part, count_part = parts
        try:
            count = int(count_part)
        except ValueError:
            continue
        if count <= 0:
            continue
        frames = tuple(frame.strip() for frame in stack_part.split(";") if frame.strip())
        if frames:
            counts[frames] += count
    return dict(counts)


def count_samples(folded_stacks: str) -> int:
    """Return the total number of samples represented by folded-stack text."""
    return sum(parse_folded_stacks(folded_stacks).values())


def build_flamegraph_tree(
    folded_stacks: str,
    *,
    root_name: str = "root",
) -> dict[str, Any]:
    """Convert folded-stack text into a nested JSON tree for flamegraph rendering."""
    parsed = parse_folded_stacks(folded_stacks)
    root: dict[str, Any] = {
        "name": root_name,
        "value": 0,
        "self_value": 0,
        "_children": {},
    }

    for frames, count in parsed.items():
        node = root
        node["value"] += count
        for frame in frames:
            children_map = node["_children"]
            child = children_map.get(frame)
            if child is None:
                child = {
                    "name": frame,
                    "value": 0,
                    "self_value": 0,
                    "_children": {},
                }
                children_map[frame] = child
            child["value"] += count
            node = child
        node["self_value"] += count

    def finalize(raw_node: dict[str, Any]) -> dict[str, Any]:
        children = [
            finalize(child)
            for child in sorted(
                raw_node["_children"].values(),
                key=lambda item: (-item["value"], item["name"]),
            )
        ]
        return {
            "name": raw_node["name"],
            "value": raw_node["value"],
            "self_value": raw_node["self_value"],
            "children": children,
        }

    return finalize(root)


def summarize_hotspots(
    folded_stacks: str,
    *,
    limit: int = 20,
) -> dict[str, Any]:
    """Rank frames by self and inclusive sample counts."""
    parsed = parse_folded_stacks(folded_stacks)
    total_samples = sum(parsed.values())
    self_counts: Counter[str] = Counter()
    total_counts: Counter[str] = Counter()

    for frames, count in parsed.items():
        self_counts[frames[-1]] += count
        for frame in set(frames):
            total_counts[frame] += count

    all_frames = set(self_counts) | set(total_counts)
    ordered = sorted(
        all_frames,
        key=lambda frame: (-self_counts[frame], -total_counts[frame], frame),
    )[: max(0, limit)]

    hotspots = [
        {
            "frame": frame,
            "self_count": self_counts[frame],
            "self_pct": (self_counts[frame] / total_samples * 100.0) if total_samples else 0.0,
            "total_count": total_counts[frame],
            "total_pct": (total_counts[frame] / total_samples * 100.0) if total_samples else 0.0,
        }
        for frame in ordered
    ]

    return {
        "total_samples": total_samples,
        "unique_stacks": len(parsed),
        "hotspots": hotspots,
    }


def diff_folded_stacks(
    baseline_folded: str,
    target_folded: str,
    *,
    limit: int = 50,
) -> dict[str, Any]:
    """Compute stack-level and leaf-frame deltas between two folded-stack profiles."""
    baseline = {
        ";".join(frames): count
        for frames, count in parse_folded_stacks(baseline_folded).items()
    }
    target = {
        ";".join(frames): count
        for frames, count in parse_folded_stacks(target_folded).items()
    }

    baseline_total = sum(baseline.values())
    target_total = sum(target.values())

    stack_deltas = []
    for stack in set(baseline) | set(target):
        base_count = baseline.get(stack, 0)
        tgt_count = target.get(stack, 0)
        delta = tgt_count - base_count
        if delta == 0:
            continue
        delta_pct = (delta / base_count * 100.0) if base_count > 0 else None
        stack_deltas.append(
            {
                "stack": stack,
                "baseline_count": base_count,
                "target_count": tgt_count,
                "delta": delta,
                "delta_pct": delta_pct,
            }
        )
    stack_deltas.sort(key=lambda item: (-abs(item["delta"]), item["stack"]))

    base_self: Counter[str] = Counter()
    tgt_self: Counter[str] = Counter()
    for stack, count in baseline.items():
        base_self[stack.rsplit(";", 1)[-1]] += count
    for stack, count in target.items():
        tgt_self[stack.rsplit(";", 1)[-1]] += count

    frame_deltas = []
    for frame in set(base_self) | set(tgt_self):
        base_count = base_self.get(frame, 0)
        tgt_count = tgt_self.get(frame, 0)
        delta = tgt_count - base_count
        if delta == 0:
            continue
        frame_deltas.append(
            {
                "frame": frame,
                "baseline_self_count": base_count,
                "target_self_count": tgt_count,
                "delta": delta,
            }
        )
    frame_deltas.sort(key=lambda item: (-abs(item["delta"]), item["frame"]))

    max_items = max(0, limit)
    return {
        "baseline_total": baseline_total,
        "target_total": target_total,
        "delta_total": target_total - baseline_total,
        "stack_deltas": stack_deltas[:max_items],
        "frame_deltas": frame_deltas[:max_items],
    }


def build_speedscope_profile(
    folded_stacks: str,
    *,
    name: str = "TachyonPulse Profile",
    sampling_interval_ms: float | None = None,
) -> dict[str, Any]:
    """Convert folded-stack text into a Speedscope sampled profile JSON payload."""
    parsed = parse_folded_stacks(folded_stacks)
    frame_indices: dict[str, int] = {}
    frames: list[dict[str, str]] = []
    samples: list[list[int]] = []
    weights: list[float] = []

    use_ms = sampling_interval_ms is not None and sampling_interval_ms > 0
    unit = "milliseconds" if use_ms else "none"
    multiplier = float(sampling_interval_ms) if use_ms else 1.0

    for stack, count in parsed.items():
        stack_indices: list[int] = []
        for frame in stack:
            idx = frame_indices.get(frame)
            if idx is None:
                idx = len(frames)
                frame_indices[frame] = idx
                frames.append({"name": frame})
            stack_indices.append(idx)
        samples.append(stack_indices)
        weights.append(count * multiplier)

    end_value = float(sum(weights))
    return {
        "$schema": "https://www.speedscope.app/file-format-schema.json",
        "exporter": "TachyonPulse",
        "name": name,
        "activeProfileIndex": 0,
        "shared": {"frames": frames},
        "profiles": [
            {
                "type": "sampled",
                "name": name,
                "unit": unit,
                "startValue": 0.0,
                "endValue": end_value,
                "samples": samples,
                "weights": weights,
            }
        ],
    }
