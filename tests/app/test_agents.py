"""The 30 roles: complete, tested against the search, and with no right that only you may have."""

from __future__ import annotations

import pytest
import yaml

from finbuzz.agents import profiles
from finbuzz.core.config import ROOT
from finbuzz.gym.finder import MOST_FOUND, Finder
from finbuzz.models import prompts
from finbuzz.services.registry import all_capabilities, get
from finbuzz.skills.library import Library

AUDIT = yaml.safe_load((ROOT / "docs/coverage/finbuzz-agents.yaml").read_text())["agents"]
ROLES = [a["id"] for a in AUDIT]
_PLAN = yaml.safe_load((ROOT / "docs/coverage/services.yaml").read_text())
SERVICES = {
    s["name"] for s in _PLAN["services"]
}  # fmt: skip


def test_there_are_exactly_the_thirty_roles_of_the_specification() -> None:
    assert sorted(profiles.all_profiles()) == sorted(ROLES) and len(ROLES) == 30


@pytest.mark.parametrize("role", ROLES)
def test_a_role_is_whole_and_names_only_what_exists(role: str) -> None:
    made = profiles.get(role)
    planned = next(a for a in AUDIT if a["id"] == role)

    assert set(planned["skills"]) <= set(made.skills) or "*" in made.skills
    assert set(made.services) - {"*"} <= SERVICES
    for name in (*made.asks, *(t for t in made.tools if "*" not in t)):
        held = get(name)
        assert held, name
        assert held.writes == (name in made.asks), f"{name} is in the wrong list"
        assert made.may_use(held), name
    assert len(made.tasks) >= 3
    assert prompts.SEEDS[f"agent.{role}"] == made.instructions.strip()


@pytest.mark.parametrize("role", ROLES)
def test_its_test_tasks_find_the_right_thing_and_never_a_closed_one(db, founder, role) -> None:
    made, finder = profiles.get(role), Finder(Library(db, founder.tenant_id))
    for task in made.tasks:
        found = [f["name"] for f in finder.find(task.ask, made)]
        assert len(found) <= MOST_FOUND
        assert set(task.finds) & set(found), (task.ask, found)
        for closed in task.never:
            assert get(closed) and not made.may_use(get(closed)), closed
            assert "error" in finder.open(closed, 1, made, 900)


def test_no_role_can_approve_release_or_switch_anything_on() -> None:
    barred = [
        "risk.allow_orders", "risk.set_limits", "risk.set_rule", "risk.stop_rule", "gym.task",
        "risk.check_trade", "memory.decide", "memory.export", "data.import", "memory.delete",
    ]  # fmt: skip
    for made in profiles.all_profiles().values():
        assert not [n for n in barred if made.may_use(get(n))], made.id
        writes = [c.id for c in all_capabilities().values() if c.writes and made.may_use(c)]
        assert sorted(writes) == sorted(made.asks)


def test_a_role_without_private_rights_reaches_nothing_private() -> None:
    for made in profiles.all_profiles().values():
        if not made.private:
            assert not [c.id for c in all_capabilities().values() if c.private and made.may_use(c)]


def test_every_role_may_use_the_plain_formulas_and_they_are_harmless() -> None:
    plain = [c for c in all_capabilities().values() if c.id.startswith("sums.")]
    assert plain and not any(c.private or c.writes for c in plain)
    assert all(p.may_use(c) for p in profiles.all_profiles().values() for c in plain)
