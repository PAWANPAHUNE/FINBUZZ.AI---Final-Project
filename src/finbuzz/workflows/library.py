"""The ready-made workflows, one YAML file each in ready/."""

from __future__ import annotations

from functools import cache
from pathlib import Path

import yaml

from finbuzz.workflows.spec import Workflow

READY = Path(__file__).with_name("ready")


@cache
def ready() -> dict[str, Workflow]:
    made = [
        Workflow.model_validate(yaml.safe_load(f.read_text(encoding="utf-8")))
        for f in sorted(READY.glob("*.yaml"))
    ]
    return {w.id: w for w in made}
