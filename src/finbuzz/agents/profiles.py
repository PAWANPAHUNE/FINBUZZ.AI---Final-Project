"""What each agent is and may do. The code reads the rights from here; a prompt cannot change them.

A profile is one YAML file in roles/. `services` and `tools` name what it may use, `asks` names
the few capabilities that change records and that it may ask you about. Everything else is closed.
"""

from __future__ import annotations

from collections.abc import Iterable
from fnmatch import fnmatchcase
from functools import cache
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field

from finbuzz.memory.records import Type
from finbuzz.models import prompts
from finbuzz.services.kit import Capability

ROLES = Path(__file__).with_name("roles")
GENERAL = "master-orchestrator"
# What only a person does, on a page, whatever a profile says. A yes to a question is not enough:
# these would change what an agent may do later, or start a second planner inside the first.
PERSON_ONLY = (
    "gym.task", "studio.agent_exam", "studio.*release*", "studio.*accept*", "risk.allow_orders",
    "risk.stop_orders", "risk.set_*", "risk.stop_rule", "risk.check_trade", "memory.decide",
    "memory.both_right", "memory.sync", "memory.export", "data.import", "settings.*",
)  # fmt: skip

FOR_ALL = ("sums.*",)
"""Plain formulas. They read no data and write nothing."""


class _Fixed(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Memory(_Fixed):
    """Which notes an agent is shown at the start, and how much room they get."""

    types: tuple[Type, ...] = ("user", "reflective")
    tokens: int = Field(600, ge=0, le=3000)


class Budget(_Fixed):
    """The most for a normal run. The effort dial makes it smaller or larger."""

    calls: int = Field(ge=2, le=40)
    tokens: int = Field(ge=5_000, le=400_000)
    minutes: int = Field(ge=1, le=60)


class Task(_Fixed):
    """A test: what somebody asks, and what the agent must reach for."""

    ask: str
    finds: tuple[str, ...]
    """Any one of these must be among the eight that the search offers this agent."""
    never: tuple[str, ...] = ()
    """Must stay closed to it, by any name."""


class Profile(_Fixed):
    id: str
    name: str
    does: str
    instructions: str
    engine: Literal["groq", "claude"]
    services: tuple[str, ...] = ()
    """Names of services, or "*"."""
    tools: tuple[str, ...] = ()
    """Single capabilities from other services, such as data.prices or sums.*"""
    asks: tuple[str, ...] = ()
    skills: tuple[str, ...]
    """Names of methods, or "*"."""
    private: bool = False
    """May use what reads your holdings, trades and notes."""
    memory: Memory = Memory()
    budget: Budget
    tasks: tuple[Task, ...] = Field(min_length=3)

    def may_use(self, held: Capability) -> bool:
        if _fits(held.id, PERSON_ONLY) or (held.private and not self.private):
            return False
        if held.writes:
            return held.id in self.asks
        named = _fits(held.id, (*FOR_ALL, *self.tools))
        return named or "*" in self.services or held.service in self.services

    def may_open(self, skill: str) -> bool:
        return "*" in self.skills or skill in self.skills


def _fits(name: str, patterns: Iterable[str]) -> bool:
    return any(fnmatchcase(name, p) for p in patterns)


@cache
def all_profiles() -> dict[str, Profile]:
    found = {}
    for file in sorted(ROLES.glob("*.yaml")):
        made = Profile.model_validate(yaml.safe_load(file.read_text(encoding="utf-8")))
        if made.id != file.stem:
            raise ValueError(f"{file.name} holds the profile {made.id}")
        found[made.id] = made
        prompts.SEEDS[f"agent.{made.id}"] = made.instructions.strip()
    return found


def get(agent: str) -> Profile:
    return all_profiles()[agent]
