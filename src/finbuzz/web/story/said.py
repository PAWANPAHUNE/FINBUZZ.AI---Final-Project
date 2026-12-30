"""One plain line each: what was asked of a service, a tool or a model, and what came."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable

from finbuzz.agents.profiles import all_profiles
from finbuzz.gym.results import SLOT
from finbuzz.services.kit import Capability
from finbuzz.services.registry import get
from finbuzz.services.run import no_figures
from finbuzz.services.words import exact, many, show
from finbuzz.web.entered import entered
from finbuzz.web.story import titles
from finbuzz.web.story.record import Kept
from finbuzz.workflows.spec import _refs, split

MOST = 220
KEPT_HERE = "kept on this Mac"
Look = Callable[[str], Kept | None]
"""The result of this name, such as r3, among those of the same agent."""


def short(text: object, most: int = MOST) -> str:
    line = exact(" ".join(str(text).split()))
    return line if len(line) <= most else line[: most - 1].rstrip() + "…"


def slots(text: str, look: Look) -> str:
    """{{r3.2}} is for a model. A person reads which figure stands there."""

    def named(ref: str, number: int) -> str:
        kept = look(ref)
        facts = kept.held["answer"]["facts"] if kept else []
        if number >= len(facts):
            return "a figure"
        return f"“{no_figures(facts[number]['label'])}” from {ref}"

    return SLOT.sub(lambda m: named(m[1], int(m[2])), text)


def values(held: Capability | None, given: dict, look: Look) -> str | None:
    """The values of a service, by the names on its page."""
    if not given:
        return None
    clear = _walk(given, look)
    try:
        lines = [f"{e['label']}: {', '.join(e['lines'])}" for e in entered(held, clear)]
    except (ValueError, TypeError, AttributeError, KeyError):
        # A model may write anything. What does not fit the form is shown as it was written.
        lines = [f"{str(k).replace('_', ' ')}: {v}" for k, v in clear.items()]
    return short("; ".join(lines)) or None


NO_REASON = "How it was found was not written down"


def why(found: dict) -> str:
    """How Finbuzz's search came to a service (gym/finder.py)."""
    if found.get("job"):
        return "This ready job names it"
    if found.get("rules"):
        return "The rule book answers this kind of question"
    parts = []
    if some := found.get("words"):
        parts.append(f"your words {joined([f'“{w}”' for w in some], 4)} stand in its description")
    if found.get("meaning"):
        parts.append("its description means nearly the same")
    text = ", and ".join(parts) or "it is only the nearest there is"
    return text[0].upper() + text[1:]


def given(held: Capability | None, wanted: dict, inputs: dict, called: dict[str, str]) -> str:
    """The values of a workflow's step: yours, fixed ones, and those that an earlier step gives.
    `called`: the title of each step."""

    def one(value: object) -> object:
        if isinstance(value, dict):
            return {k: one(v) for k, v in value.items()}
        if isinstance(value, list):
            return [one(v) for v in value]
        if not _refs(value):
            return value
        head, path = split(value)
        if head == "input":
            return inputs.get(path[0])
        return f"from “{called.get(head, head)}”"

    return values(held, one(wanted), lambda _: None) or ""


def _walk(value: object, look: Look) -> object:
    if isinstance(value, dict):
        return {str(k): _walk(v, look) for k, v in value.items()}
    if isinstance(value, list):
        return [_walk(v, look) for v in value]
    return slots(value, look) if isinstance(value, str) else value


def wants(action: dict) -> str:
    """One thing a model wants to do, to go behind "Wants to"."""
    given, name = action["given"], str(action["given"].get("name", ""))
    about = f"“{short(titles.service(name), 60)}”" if get(name) else short(name, 60)
    return {
        "find": f"look for “{short(given.get('words', ''), 60)}”",
        "open": f"read about {about}", "use": f"use {about}",
        "calculate": "work out a sum", "decide": "note a decision",
        "helper": f"ask {role(given.get('agent', ''))}", "program": "run a small program",
    }.get(action["name"], f"use {short(action['name'].replace('_', ' '), 40)}")  # fmt: skip


def role(agent: object) -> str:
    held = all_profiles().get(str(agent))
    return held.name if held else "a specialist"


def figures(kept: Kept) -> str:
    """A result that no model may see, without any of its figures."""
    count = len(kept.held["answer"].get("facts") or ())
    return f"{many(count, 'figure')}, {KEPT_HERE}" if count else KEPT_HERE.capitalize()


def words(text: str) -> str:
    return many(len(text.split()), "word")


def counted(parts: list[str]) -> str:
    """The same wish twice is said once: "work out a sum (2 times)"."""
    times = Counter(parts)
    return joined([p if n == 1 else f"{p} ({n} times)" for p, n in times.items()])


def joined(parts: list[str], most: int = 3) -> str:
    """a, b, c and 5 more"""
    left = len(parts) - most
    if left > 0:
        return f"{', '.join(parts[:most])} and {left} more"
    return " and ".join(filter(None, [", ".join(parts[:-1]), *parts[-1:]]))


def show_one(facts: list[dict]) -> str:
    return show(facts[0]["value"], facts[0]["unit"]) if facts else "Nothing"
