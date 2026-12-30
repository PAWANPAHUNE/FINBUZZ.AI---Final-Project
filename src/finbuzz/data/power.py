"""Is there enough power for work that nobody waits for?

Asked from macOS through its own library: the fetch program may not start another program.
"""

from __future__ import annotations

import ctypes
from typing import NamedTuple

LEAST_PERCENT = 20
"""On battery, below this, nothing runs by itself."""
_IOKIT = "/System/Library/Frameworks/IOKit.framework/IOKit"
_PLUGGED_IN = -2.0
"""What macOS says for "unlimited time left"."""


class Power(NamedTuple):
    plugged: bool
    percent: int | None
    """None: this computer has no battery, or does not say."""


def enough() -> bool:
    read = _read()
    return read.plugged or read.percent is None or read.percent >= LEAST_PERCENT


def _read() -> Power:
    try:
        kit = ctypes.CDLL(_IOKIT)
        left, percent = kit.IOPSGetTimeRemainingEstimate, kit.IOPSGetPercentRemaining
    except (OSError, AttributeError):
        return Power(True, None)
    left.restype = ctypes.c_double
    held, charging, full = ctypes.c_int(), ctypes.c_bool(), ctypes.c_bool()
    failed = percent(ctypes.byref(held), ctypes.byref(charging), ctypes.byref(full))
    return Power(left() == _PLUGGED_IN, None if failed else held.value)
