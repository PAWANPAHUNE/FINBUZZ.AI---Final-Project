"""Where a saved step stands in its run. The key says it, and this is the only place that reads it.

turn:2                    a model was asked for the second time
turn:2:do:0               the first action it chose
turn:2:do:0:step:1:prices a step inside the service that this action used
turn:2:do:0:h:turn:1      the first turn of the helper that this action asked
flow:screen               a step of a workflow. What happens inside begins with "screen:"
"""

from __future__ import annotations

import re

ROOT = "service"
"""The turn that stands for the whole of a single service."""
_HOLDS = re.compile(r"(?:.*:)?turn:\d+(?::do:\d+(?::use:\d+)?)?")
_TURN = re.compile(r"(.*:)?turn:(\d+)")
_STEP = re.compile(r"(?:.*:)?step:\d+:(.+)")
HELPER = ":h:"


def parent(key: str, flow: set[str] = frozenset()) -> str | None:
    """The turn inside which it happened. `flow`: the names of a workflow's steps."""
    if key.startswith("flow:"):
        return None
    parts = key.split(":")
    for end in range(len(parts) - 1, 0, -1):
        outer = ":".join(parts[:end])
        if _HOLDS.fullmatch(outer):
            return outer
        if end == 1 and outer in flow:
            return f"flow:{outer}"
    return None


def turn(key: str) -> tuple[str, int] | None:
    """The desk and the number of a model turn of the Gym: ("", 2) for turn:2."""
    found = _TURN.fullmatch(key)
    return (found[1] or "", int(found[2])) if found else None


def step(key: str) -> str | None:
    """The name of a step inside a service."""
    found = _STEP.fullmatch(key)
    return found[1] if found else None


def is_helpers(key: str) -> bool:
    return HELPER in key
