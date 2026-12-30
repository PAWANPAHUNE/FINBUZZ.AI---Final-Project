"""Helpers: at most three, one level deep, each with a clean context and never more rights than the
agent that asked. What comes back is short, checked, and carries its sources and limits."""

from __future__ import annotations

from collections.abc import Callable

from finbuzz.agents.profiles import GENERAL, Profile, all_profiles
from finbuzz.core import policy
from finbuzz.gym import results
from finbuzz.gym.budget import Room, room
from finbuzz.gym.desk import Ask, Desk, Refusal
from finbuzz.harness import belongs
from finbuzz.services.kit import Capability

MOST_CALLS = 6
MOST_WORDS = 1200
"""Characters of a helper's summary."""
KEPT_BACK = 2
"""Calls that stay with the main agent, so that it can still answer."""
Solve = Callable[[Desk], str]
"""Works until the desk's task is answered."""


class Narrowed:
    """A specialist's profile, cut down to what the asking agent may do. It changes no records."""

    def __init__(self, own: Profile, asking: Profile) -> None:
        self._own, self._asking = own, asking

    def __getattr__(self, name: str) -> object:
        return getattr(self._own, name)

    def may_use(self, held: Capability) -> bool:
        both = self._own.may_use(held) and self._asking.may_use(held)
        return both and not held.writes

    def may_open(self, skill: str) -> bool:
        return self._own.may_open(skill) and self._asking.may_open(skill)


def ask(solve: Solve, may_judge: bool, desk: Desk, key: str, given: Ask) -> dict:
    """One helper from start to finish. Its steps are saved below the step that asked for it."""
    chosen = given.agent or desk.finder.specialist(given.task, desk.profile)
    own = all_profiles().get(chosen)
    if own is None or own.id in (GENERAL, desk.profile.id):
        raise Refusal("no specialist fits. Leave agent empty to have one picked, or do it yourself")
    inner = Desk(
        desk.run, desk.data, Narrowed(own, desk.profile), _room(desk, own), desk.finder,
        task=given.task, prefix=f"{key}:h:", named=f"h{desk.helped + 1}.", powers=desk.powers,
        most_told=desk.most_told,
    )  # fmt: skip
    inner.limits = desk.limits
    from finbuzz.gym import work

    text = solve(inner)
    known = work.proofs(inner) + work.methods(inner)
    wrong = work.taken_out(inner, text, told=True)
    text = belongs.withheld(text, wrong)
    removed = len(results.without_proof(text, known)) + len(wrong)
    says = results.written_out(text, known, lambda ref, n: f"{{{{{ref}.{n}}}}}")
    if not may_judge and policy.classify(says) == "security_opinion":
        says = "Its words were a judgement and were left out. Use its results."
    held = list(inner.results.values())
    left = [a["left"] for _, a in sorted(inner.said.items()) if a.get("left")]
    told = {
        "agent": own.id, "says": _cut(says),
        "results": [
            {"ref": k["ref"], "title": k["title"], "sources": sorted(
                {s["provider"] for s in k["sources"]}), "figures": k["told"].get("facts", [])[:6]}
            for k in held if not k.get("quiet")
        ],
        "cut_short": inner.ended, "numbers_removed": removed,
        "not_done": sum("left" in a and not a.get("hushed") for a in inner.said.values()),
    }  # fmt: skip
    return {
        "told": {k: v for k, v in told.items() if v}, "results": held,
        "assumed": work.assumed(inner), "made_up": work.made_up(inner), "all_left": left,
    }  # fmt: skip


def _room(desk: Desk, own: Profile) -> Room:
    """A part of what the asking agent has left. A helper adds nothing to the budget."""
    calls = min(desk.room.calls - desk.meter.calls - KEPT_BACK, own.budget.calls, MOST_CALLS)
    tokens = min((desk.room.tokens - desk.meter.tokens) // 2, own.budget.tokens)
    if calls < 2 or tokens <= 0:
        raise Refusal("too little of the budget is left for a helper. Go on without one")
    return Room(calls, tokens, room(own.budget, "normal").minutes)


def _cut(text: str) -> str:
    if len(text) <= MOST_WORDS:
        return text
    return text[:MOST_WORDS].rsplit(" ", 1)[0] + " …"
