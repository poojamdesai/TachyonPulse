"""Capability detection and explicit stub for future Python 3.15 external PID profiling."""

from __future__ import annotations

import platform
import sys

from backend.app.profiler.base import UnsupportedProfilerError


class ExternalPidProfiler:
    """Placeholder interface for future out-of-process Python 3.15 / Tachyon attachment.

    Python 3.15 is not installed in the current environment, and the exact Tachyon
    external PID attachment API and OS permission requirements remain unverified.
    """

    name = "external_pid_tachyon"

    @classmethod
    def check_support(cls) -> tuple[bool, str]:
        if sys.version_info < (3, 15):
            return (
                False,
                f"External PID attachment requires Python 3.15+ (running {platform.python_version()}). "
                "The exact Tachyon API and platform permission requirements remain unverified.",
            )
        return (
            False,
            "Python 3.15+ detected, but the external Tachyon PID adapter is not yet verified or wired.",
        )

    def attach(self, pid: int) -> None:
        _, reason = self.check_support()
        raise UnsupportedProfilerError(
            f"Cannot attach to PID {pid}: {reason}"
        )


def get_profiler_capabilities() -> dict[str, object]:
    """Describe profiling backends available in the current Python runtime."""
    external_supported, external_reason = ExternalPidProfiler.check_support()
    return {
        "python_version": platform.python_version(),
        "platform": platform.platform(),
        "active_backend": "in_process_sampling",
        "available_backends": ["in_process_sampling"],
        "external_pid_supported": external_supported,
        "external_pid_reason": external_reason,
        "requirements_note": (
            "In-process sampling uses Python stdlib sys._current_frames() on the target thread "
            "and asyncio task stack inspection. External PID attachment requires explicit "
            "authorization, platform ptrace/debug permissions, and a verified Python 3.15+ API."
        ),
    }
