"""What macOS says about one process: its memory, what it wrote, and what it left behind."""

from __future__ import annotations

import ctypes
from dataclasses import dataclass
from functools import cache

_NAMES = (
    "user", "system", "idle", "interrupts", "pageins", "wired", "resident", "footprint", "started",
    "exited", "child_user", "child_system", "child_idle", "child_interrupts", "child_pageins",
    "child_elapsed", "read", "written", "cpu_default", "cpu_maintenance", "cpu_background",
    "cpu_utility", "cpu_legacy", "cpu_initiated", "cpu_interactive", "billed", "serviced",
    "logical_writes", "most_footprint", "instructions", "cycles", "billed_energy",
    "serviced_energy", "interval_footprint", "runnable",
)  # fmt: skip
_FLAVOUR = 4
_SHM = b"kern.sysv.ipcs.shm"
_SHM_RECORD = 76
_MAGIC, _NEXT, _REMOVE = 1, 2, 0


class _Usage(ctypes.Structure):
    """rusage_info_v4 from <sys/resource.h>."""

    _fields_ = [("uuid", ctypes.c_uint8 * 16), *((n, ctypes.c_uint64) for n in _NAMES)]


class _Asked(ctypes.Structure):
    """IPCS_command from xnu's <sys/ipcs.h>, which the ipcs program uses."""

    _fields_ = [
        ("magic", ctypes.c_int), ("what", ctypes.c_int), ("cursor", ctypes.c_int),
        ("size", ctypes.c_int), ("data", ctypes.c_void_p),
    ]  # fmt: skip


@dataclass(frozen=True)
class Usage:
    footprint: int = 0
    written: int = 0
    """Bytes handed to files, also to files that no folder shows any more."""
    started: int = 0
    """With the process id this names one process: a later one with the same id differs."""


@cache
def _library() -> ctypes.CDLL:
    return ctypes.CDLL("/usr/lib/libproc.dylib")


def usage(pid: int) -> Usage:
    """All zero when there is no such process, or it is not ours to look at."""
    raw = _Usage()
    if _library().proc_pid_rusage(pid, _FLAVOUR, ctypes.byref(raw)):
        return Usage()
    return Usage(raw.footprint, raw.logical_writes, raw.started)


def drop_shared_memory(pid: int) -> int:
    """Removes the shared memory that this process made. macOS keeps it after the process ends."""
    gone = 0
    for number, creator in _shared_memory():
        if creator == pid and _library().shmctl(number, _REMOVE, None) == 0:
            gone += 1
    return gone


def _shared_memory() -> list[tuple[int, int]]:
    """The id and the creator of every segment on this computer."""
    found, cursor = [], 0
    while True:
        record = ctypes.create_string_buffer(_SHM_RECORD)
        asked = _Asked(_MAGIC, _NEXT, cursor, _SHM_RECORD, ctypes.addressof(record))
        size = ctypes.c_size_t(ctypes.sizeof(asked))
        if _library().sysctlbyname(
            _SHM, ctypes.byref(asked), ctypes.byref(size), ctypes.byref(asked), size
        ):
            return found
        cursor = asked.cursor
        sequence = int.from_bytes(record.raw[18:20], "little")
        creator = int.from_bytes(record.raw[36:40], "little")
        found.append((ctypes.c_int(sequence << 16 | (cursor - 1)).value, creator))
