"""Test runs that are killed leave a database server behind. The next run ends it."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from .conftest import RUN, sweep


def test_only_the_databases_of_dead_test_runs_are_removed(tmp_path: Path) -> None:
    ended = subprocess.Popen([sys.executable, "-c", ""])
    ended.wait()
    for name, mark in {"fb-dead": ended.pid, "fb-alive": os.getpid(), "fb-odd": "?"}.items():
        (tmp_path / name).mkdir()
        (tmp_path / name / RUN).write_text(str(mark))
    (tmp_path / "fb-unmarked").mkdir()

    sweep(tmp_path)

    assert {p.name for p in tmp_path.iterdir()} == {"fb-alive", "fb-odd", "fb-unmarked"}
