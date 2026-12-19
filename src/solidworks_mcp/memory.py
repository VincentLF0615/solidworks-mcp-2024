"""System memory probe and a small guard for long SolidWorks sessions.

SolidWorks can survive low physical RAM by paging, but it fails or shows a
blocking warning when Windows commit runs out. The guard therefore watches
both physical memory and commit, and refuses only operations that are about to
load more geometry when commit is critical. It never closes a user document
automatically; close_idle_documents is an explicit, confirmed tool.
"""

from __future__ import annotations

import ctypes
import os
import sys
from dataclasses import dataclass

from .errors import SolidWorksError

_MB = 1024 * 1024


@dataclass
class MemorySnapshot:
    total_mb: float
    available_mb: float
    commit_total_mb: float | None = None
    commit_available_mb: float | None = None

    @property
    def free_mb(self) -> float:
        if self.commit_available_mb is None:
            return self.available_mb
        return min(self.available_mb, self.commit_available_mb)

    def describe(self) -> dict:
        out = {
            "total_mb": round(self.total_mb),
            "available_mb": round(self.available_mb),
            "free_mb": round(self.free_mb),
        }
        if self.commit_total_mb is not None:
            out["commit_total_mb"] = round(self.commit_total_mb)
        if self.commit_available_mb is not None:
            out["commit_available_mb"] = round(self.commit_available_mb)
        return out


class _MemoryStatusEx(ctypes.Structure):
    _fields_ = [
        ("dwLength", ctypes.c_ulong),
        ("dwMemoryLoad", ctypes.c_ulong),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


def probe_system() -> MemorySnapshot:
    """Return physical and commit memory; never raise."""
    try:
        if sys.platform == "win32":
            status = _MemoryStatusEx()
            status.dwLength = ctypes.sizeof(_MemoryStatusEx)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                return MemorySnapshot(
                    total_mb=status.ullTotalPhys / _MB,
                    available_mb=status.ullAvailPhys / _MB,
                    commit_total_mb=status.ullTotalPageFile / _MB,
                    commit_available_mb=status.ullAvailPageFile / _MB,
                )
        pages = os.sysconf("SC_PHYS_PAGES")
        page_size = os.sysconf("SC_PAGE_SIZE")
        available = os.sysconf("SC_AVPHYS_PAGES") if "SC_AVPHYS_PAGES" in os.sysconf_names else pages
        return MemorySnapshot(total_mb=pages * page_size / _MB, available_mb=available * page_size / _MB)
    except Exception:
        return MemorySnapshot(total_mb=0.0, available_mb=float("inf"))


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, str(default)))
    except (TypeError, ValueError):
        return default


class MemoryGuard:
    """Cheap preflight check plus an explicit status report."""

    HEAVY_OPERATIONS = frozenset({
        "new_part", "new_assembly", "open_part", "open_assembly",
        "insert_component", "replace_component", "delete_component",
        "set_component_transform", "add_mate", "delete_mate", "suppress_mate",
        "check_motion", "swept_region", "make_drawing", "execute_plan",
    })

    def __init__(self, probe=probe_system, min_free_mb: int | None = None,
                 critical_free_mb: int | None = None, enabled: bool | None = None) -> None:
        self.probe = probe
        self.enabled = _env_int("SOLIDWORKS_MCP_MEMORY_GUARD", 1) != 0 if enabled is None else enabled
        self.min_free_mb = _env_int("SOLIDWORKS_MCP_MEMORY_MIN_FREE_MB", 6144) if min_free_mb is None else min_free_mb
        self.critical_free_mb = _env_int("SOLIDWORKS_MCP_MEMORY_CRITICAL_FREE_MB", 4096) if critical_free_mb is None else critical_free_mb

    def check(self, operation: str = "") -> None:
        if not self.enabled or operation not in self.HEAVY_OPERATIONS:
            return
        snap = self.probe()
        if snap.total_mb and snap.free_mb < self.critical_free_mb:
            raise SolidWorksError(
                f"MEMORY_LOW: only {snap.free_mb:.0f} MB of memory/commit is free "
                f"(critical threshold {self.critical_free_mb} MB); '{operation}' would load more data. "
                "Close other applications, or use close_idle_documents, then retry. "
                "If SolidWorks has been running a long time, save and restart it."
            )

    def status(self) -> dict:
        snap = self.probe()
        return {
            "ok": True,
            "enabled": self.enabled,
            "memory": snap.describe(),
            "low": bool(snap.total_mb and snap.free_mb < self.min_free_mb),
            "critical": bool(snap.total_mb and snap.free_mb < self.critical_free_mb),
            "thresholds": {
                "min_free_mb": self.min_free_mb,
                "critical_free_mb": self.critical_free_mb,
            },
        }
