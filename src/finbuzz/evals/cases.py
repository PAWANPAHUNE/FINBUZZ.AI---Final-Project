"""Synthetic, labelled cases. Every company in them is made up.

The labels are read only by the code that gives marks. No model has a tool that reads files.
"""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path

_FOLDER = Path(__file__).with_name("cases")


@cache
def _all(name: str) -> tuple[dict, ...]:
    return tuple(json.loads((_FOLDER / f"{name}.json").read_text()))


def load(name: str, part: str | None = None) -> list[dict]:
    """`part` is exam, learn or unseen, for the kinds that are split."""
    return [c for c in _all(name) if part is None or c["set"] == part]
