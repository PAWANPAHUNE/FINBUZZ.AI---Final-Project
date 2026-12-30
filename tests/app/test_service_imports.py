"""The packages of the services need each other. Whichever is read first, all of them load."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

import finbuzz

NAMES = ("portfolio", "reports", "risk", "studio", "theses", "files")


@pytest.mark.parametrize("name", NAMES)
def test_every_package_can_be_the_first(name) -> None:
    done = subprocess.run(
        [sys.executable, "-c", f"import finbuzz.services.{name}"], capture_output=True, text=True,
        cwd=Path(finbuzz.__file__).parents[1], timeout=60, check=False,
    )  # fmt: skip
    assert done.returncode == 0, done.stderr[-600:]
