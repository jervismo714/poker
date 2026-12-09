"""What this computer can do: memory, cores, staying awake."""

from __future__ import annotations

import contextlib
import ctypes
import os
import platform
import subprocess
import sys

GB_PER_MILLION_INFOSETS = 1.0  # flat-array tables (docs/compact-storage.md): ~0.4 steady, ~0.8 while reading a classic checkpoint
MERGE_GB_PER_MILLION = 2.5


def available_ram_gb() -> float:
    if sys.platform == "win32":
        class Status(ctypes.Structure):
            _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong),
                        ("total", ctypes.c_ulonglong), ("avail", ctypes.c_ulonglong),
                        ("tpf", ctypes.c_ulonglong), ("apf", ctypes.c_ulonglong),
                        ("tv", ctypes.c_ulonglong), ("av", ctypes.c_ulonglong),
                        ("ext", ctypes.c_ulonglong)]
        status = Status(length=ctypes.sizeof(Status))
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
        return status.avail / 2**30
    if sys.platform.startswith("linux"):
        with open("/proc/meminfo") as f:
            for line in f:
                if line.startswith("MemAvailable"):
                    return int(line.split()[1]) / 2**20
    total = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30
    return total * 0.6  # macOS: no cheap "available" figure; assume the rest is in use


def describe() -> str:
    """Kind of computer, shown beside its contributions (nothing that names the owner)."""
    return f"{platform.system()} {platform.machine()}, {os.cpu_count() or '?'} cores"


def can_fork() -> bool:
    return hasattr(os, "fork")


def default_workers(ram_gb: float, infosets: int) -> int:
    """Workers the CPU and RAM can feed (one only where fork is missing, i.e. native Windows)."""
    if not can_fork():
        return 1
    per_worker = max(1.0, infosets / 1e6 * GB_PER_MILLION_INFOSETS * 0.5)  # tables are mostly shared
    by_ram = int((ram_gb * 0.8 - infosets / 1e6 * GB_PER_MILLION_INFOSETS) / per_worker) + 1
    return max(1, min((os.cpu_count() or 2) - 1, by_ram, 8))


def training_ram_needed_gb(infosets: int) -> float:
    return infosets / 1e6 * GB_PER_MILLION_INFOSETS / 0.8


def merge_ram_needed_gb(infosets: int) -> float:
    return infosets / 1e6 * MERGE_GB_PER_MILLION + 2.0


@contextlib.contextmanager
def keep_awake():
    """Stop the computer sleeping while a long run is going."""
    helper = None
    if sys.platform == "win32":
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)  # continuous + system required
    elif sys.platform == "darwin":
        with contextlib.suppress(OSError):
            helper = subprocess.Popen(["caffeinate", "-i", "-w", str(os.getpid())])
    try:
        yield
    finally:
        if helper is not None:
            helper.terminate()
        if sys.platform == "win32":
            ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)
