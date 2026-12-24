"""Core types, frame formatting, and asyncio stack inspection utilities."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from pathlib import PurePath
import sys
import threading
from types import FrameType
from typing import Protocol


class UnsupportedProfilerError(RuntimeError):
    """Raised when a requested profiling backend is unavailable on this runtime."""


@dataclass(frozen=True)
class StackSample:
    """Single root-to-leaf stack sample captured for a Python thread."""

    timestamp: float
    thread_id: int
    frames: list[str]


@dataclass(frozen=True)
class ProfilerStatus:
    """Point-in-time status summary for a sampling profiler."""

    running: bool
    backend: str
    target_thread_id: int | None
    interval_ms: float | None
    sample_count: int
    dropped_samples: int
    elapsed_ms: float
    label: str | None
    include_locations: bool = False


@dataclass(frozen=True)
class CaptureResult:
    """Completed sampling result containing raw samples and folded output."""

    samples: list[StackSample]
    sample_count: int
    dropped_samples: int
    duration_ms: float
    interval_ms: float
    target_thread_id: int
    folded_stacks: str
    label: str | None = None
    metadata: dict[str, object] = field(default_factory=dict)


class ProfilerBackend(Protocol):
    """Common interface for in-process and future external-PID profiler backends."""

    name: str

    def start(
        self,
        *,
        interval_ms: float = 10.0,
        max_samples: int = 20_000,
        target_thread_id: int | None = None,
        label: str | None = None,
        include_locations: bool = False,
    ) -> ProfilerStatus: ...

    def stop(self) -> CaptureResult: ...

    def status(self) -> ProfilerStatus: ...


def _sanitize_frame_part(value: str) -> str:
    """Remove folded-stack delimiter characters from frame names."""
    return value.replace(";", ":").replace("\n", " ").replace("\r", " ").strip()


def format_frame(frame: FrameType, *, include_locations: bool = False) -> str:
    """Format a Python frame into a concise, folded-stack-safe label."""
    code = frame.f_code
    module_name = frame.f_globals.get("__name__")
    qualname = getattr(code, "co_qualname", code.co_name)

    if isinstance(module_name, str) and module_name:
        label = f"{module_name}.{qualname}"
    else:
        filename = PurePath(code.co_filename).name
        label = f"{filename}:{qualname}"

    if include_locations:
        filename = PurePath(code.co_filename).name
        label = f"{label} ({filename}:{frame.f_lineno})"

    return _sanitize_frame_part(label)


def extract_frame_stack(
    frame: FrameType | None,
    *,
    include_locations: bool = False,
    max_depth: int = 256,
) -> list[str]:
    """Walk ``f_back`` from leaf to root and return root-to-leaf frame labels."""
    frames: list[str] = []
    current = frame
    depth = 0
    while current is not None and depth < max_depth:
        frames.append(format_frame(current, include_locations=include_locations))
        current = current.f_back
        depth += 1
    frames.reverse()
    return frames


def extract_thread_stack(
    thread_id: int | None = None,
    *,
    include_locations: bool = False,
    max_depth: int = 256,
) -> list[str]:
    """Capture the current root-to-leaf Python stack for ``thread_id``."""
    target_id = threading.get_ident() if thread_id is None else thread_id
    frame = sys._current_frames().get(target_id)
    if frame is None:
        return []
    return extract_frame_stack(
        frame, include_locations=include_locations, max_depth=max_depth
    )


def inspect_asyncio_tasks(*, include_locations: bool = False) -> list[dict[str, object]]:
    """Return metadata and root-to-leaf stacks for tasks on the running event loop."""
    loop = asyncio.get_running_loop()
    tasks = sorted(asyncio.all_tasks(loop), key=lambda task: task.get_name())
    results: list[dict[str, object]] = []

    for task in tasks:
        if task.cancelled():
            state = "cancelled"
        elif task.done():
            state = "done"
        else:
            state = "pending"

        coro = task.get_coro()
        coro_name = getattr(coro, "__qualname__", None) or getattr(
            coro, "__name__", type(coro).__name__
        )
        stack_frames = [
            format_frame(frame, include_locations=include_locations)
            for frame in task.get_stack(limit=128)
        ]
        results.append(
            {
                "name": task.get_name(),
                "state": state,
                "coroutine": _sanitize_frame_part(str(coro_name)),
                "stack": stack_frames,
            }
        )

    return results
