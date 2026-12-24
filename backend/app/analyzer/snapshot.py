"""In-memory profile snapshots for the local TachyonPulse API."""

from __future__ import annotations

from dataclasses import dataclass, field
import threading
from time import time
from typing import Any
from uuid import uuid4

from backend.app.analyzer.folded import count_samples


@dataclass
class ProfileSnapshot:
    id: str
    created_at: float
    label: str
    folded_stacks: str
    sample_count: int = 0
    duration_ms: float | None = None
    source: str = "manual"
    sampling_interval_ms: float | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


class SnapshotStore:
    def __init__(self, max_snapshots: int = 100) -> None:
        if max_snapshots <= 0:
            raise ValueError("max_snapshots must be greater than zero")
        self.max_snapshots = max_snapshots
        self._lock = threading.Lock()
        self.snapshots: dict[str, ProfileSnapshot] = {}

    def create(
        self,
        label: str,
        folded_stacks: str,
        *,
        sample_count: int | None = None,
        duration_ms: float | None = None,
        source: str = "manual",
        sampling_interval_ms: float | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> ProfileSnapshot:
        effective_count = (
            count_samples(folded_stacks) if sample_count is None else sample_count
        )
        snapshot = ProfileSnapshot(
            id=uuid4().hex,
            created_at=time(),
            label=label.strip() or "Untitled snapshot",
            folded_stacks=folded_stacks,
            sample_count=effective_count,
            duration_ms=duration_ms,
            source=source,
            sampling_interval_ms=sampling_interval_ms,
            metadata=dict(metadata) if metadata else {},
        )
        with self._lock:
            self.snapshots[snapshot.id] = snapshot
            while len(self.snapshots) > self.max_snapshots:
                oldest_id = min(
                    self.snapshots,
                    key=lambda snapshot_id: self.snapshots[snapshot_id].created_at,
                )
                del self.snapshots[oldest_id]
        return snapshot

    def get(self, snapshot_id: str) -> ProfileSnapshot | None:
        with self._lock:
            return self.snapshots.get(snapshot_id)

    def list(self) -> list[ProfileSnapshot]:
        with self._lock:
            return sorted(
                self.snapshots.values(),
                key=lambda snapshot: snapshot.created_at,
                reverse=True,
            )

    def update_label(self, snapshot_id: str, label: str) -> ProfileSnapshot | None:
        cleaned = label.strip()
        if not cleaned:
            raise ValueError("label must not be empty")
        with self._lock:
            snapshot = self.snapshots.get(snapshot_id)
            if snapshot is None:
                return None
            snapshot.label = cleaned
            return snapshot

    def delete(self, snapshot_id: str) -> bool:
        with self._lock:
            return self.snapshots.pop(snapshot_id, None) is not None

    def clear(self) -> int:
        with self._lock:
            removed = len(self.snapshots)
            self.snapshots.clear()
            return removed

    def count(self) -> int:
        with self._lock:
            return len(self.snapshots)
