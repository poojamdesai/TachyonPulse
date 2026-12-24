"""Environment-backed runtime configuration for the TachyonPulse backend."""

from dataclasses import dataclass
import os

DEFAULT_CORS_ORIGINS: tuple[str, ...] = (
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
)


def _env_float(name: str, default: float, *, minimum: float) -> float:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    value = float(raw)
    if value < minimum:
        raise ValueError(f"{name} must be >= {minimum}, got {value}")
    return value


def _env_int(name: str, default: int, *, minimum: int) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    value = int(raw)
    if value < minimum:
        raise ValueError(f"{name} must be >= {minimum}, got {value}")
    return value


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    normalized = raw.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"{name} must be a boolean value, got {raw!r}")


def _env_csv(name: str, default: tuple[str, ...]) -> tuple[str, ...]:
    raw = os.getenv(name)
    if raw is None:
        return default
    items = tuple(part.strip() for part in raw.split(",") if part.strip())
    return items or default


@dataclass(frozen=True)
class Settings:
    """In-memory backend settings configurable via ``TACHYONPULSE_*`` env vars."""

    stall_threshold_ms: float = 20.0
    monitor_interval_ms: float = 5.0
    max_stall_events: int = 50
    capture_stall_stacks: bool = True
    max_snapshots: int = 100
    default_sampling_interval_ms: float = 10.0
    max_samples: int = 20_000
    cors_origins: tuple[str, ...] = DEFAULT_CORS_ORIGINS

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            stall_threshold_ms=_env_float(
                "TACHYONPULSE_STALL_THRESHOLD_MS", 20.0, minimum=0.1
            ),
            monitor_interval_ms=_env_float(
                "TACHYONPULSE_MONITOR_INTERVAL_MS", 5.0, minimum=0.1
            ),
            max_stall_events=_env_int(
                "TACHYONPULSE_MAX_STALL_EVENTS", 50, minimum=1
            ),
            capture_stall_stacks=_env_bool(
                "TACHYONPULSE_CAPTURE_STALL_STACKS", True
            ),
            max_snapshots=_env_int(
                "TACHYONPULSE_MAX_SNAPSHOTS", 100, minimum=1
            ),
            default_sampling_interval_ms=_env_float(
                "TACHYONPULSE_SAMPLING_INTERVAL_MS", 10.0, minimum=1.0
            ),
            max_samples=_env_int(
                "TACHYONPULSE_MAX_SAMPLES", 20_000, minimum=1
            ),
            cors_origins=_env_csv(
                "TACHYONPULSE_CORS_ORIGINS", DEFAULT_CORS_ORIGINS
            ),
        )
