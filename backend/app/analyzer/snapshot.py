"""In-memory profile snapshots for the local TachyonPulse API."""

from dataclasses import dataclass
from time import time
from uuid import uuid4


@dataclass
class ProfileSnapshot:
    id: str
    created_at: float
    label: str
    folded_stacks: str


class SnapshotStore:
    def __init__(self, max_snapshots: int = 100) -> None:
        if max_snapshots <= 0:
            raise ValueError("max_snapshots must be greater than zero")
        self.max_snapshots = max_snapshots
        self.snapshots: dict[str, ProfileSnapshot] = {}

    def create(self, label: str, folded_stacks: str) -> ProfileSnapshot:
        snapshot = ProfileSnapshot(
            id=uuid4().hex,
            created_at=time(),
            label=label.strip() or "Untitled snapshot",
            folded_stacks=folded_stacks,
        )
        self.snapshots[snapshot.id] = snapshot
        if len(self.snapshots) > self.max_snapshots:
            oldest_id = min(
                self.snapshots,
                key=lambda snapshot_id: self.snapshots[snapshot_id].created_at,
            )
            del self.snapshots[oldest_id]
        return snapshot

    def get(self, snapshot_id: str) -> ProfileSnapshot | None:
        return self.snapshots.get(snapshot_id)

    def list(self) -> list[ProfileSnapshot]:
        return sorted(
            self.snapshots.values(),
            key=lambda snapshot: snapshot.created_at,
            reverse=True,
        )
