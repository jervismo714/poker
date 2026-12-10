"""What this computer can do: memory, cores, staying awake."""

from __future__ import annotations

import contextlib
import ctypes
import os
import platform
import subprocess
import sys

GB_PER_MILLION_INFOSETS = 0.6  # flat-array tables (docs/compact-storage.md): 0.55 measured with 2 workers; the 0.8 read peak is in a short-lived child
MERGE_GB_PER_MILLION = 2.5  # classic dict-based merge
COMPACT_MERGE_GB_PER_MILLION = 1.1  # compact tables: ~0.8 in the transient loader child reading a classic contribution, ~0.3 held
MERGE_BASE_GB = 2.0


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


def merge_ram_needed_gb(infosets: int, classic: bool = False) -> float:
    per_million = MERGE_GB_PER_MILLION if classic else COMPACT_MERGE_GB_PER_MILLION
    return infosets / 1e6 * per_million + MERGE_BASE_GB


def max_infosets(ram_gb: float, classic_merge: bool = False) -> int:
    """Most situations training may grow to: what fits in 80% of RAM for training and for merging the result."""
    per_million = MERGE_GB_PER_MILLION if classic_merge else COMPACT_MERGE_GB_PER_MILLION
    training = ram_gb * 0.8 / GB_PER_MILLION_INFOSETS
    merging = (ram_gb * 0.8 - MERGE_BASE_GB) / per_million
    return int(min(training, merging) * 1e6)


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
