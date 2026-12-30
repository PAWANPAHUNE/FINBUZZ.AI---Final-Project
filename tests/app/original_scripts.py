"""Loads a script of the original project, to compare our results with its own."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

SKILLS = Path(__file__).parents[2] / "upstream/claude-trading-skills/skills"


def original(skill: str, script: str) -> ModuleType:
    folder = SKILLS / skill / "scripts"
    if not folder.exists():
        pytest.skip("the original project is not on this computer")
    name = f"original_{script}"
    if name in sys.modules:
        return sys.modules[name]
    sys.path.insert(0, str(folder))
    try:
        spec = importlib.util.spec_from_file_location(name, folder / f"{script}.py")
        made = importlib.util.module_from_spec(spec)
        sys.modules[name] = made
        spec.loader.exec_module(made)
    finally:
        sys.path.remove(str(folder))
    return made
