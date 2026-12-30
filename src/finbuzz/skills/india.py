"""What changes in an original skill for India. The original text stays as it is.

The first version of each overlay is made from the audit record of the skill. Its own fingerprint
tells one version from another. You can write a new version; it goes through quarantine like any
other skill.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cache

import yaml

from finbuzz.core.config import ROOT
from finbuzz.models.prompts import digest

RECORDS = ROOT / "docs" / "coverage" / "skills"
FIT = {
    "adaptable": "The method works for India with Indian data.",
    "equivalent_needed": "India needs its own version of the data or the thresholds.",
    "proxy_only": "India has only an indirect measure for this.",
    "not_applicable": "This does not apply to India.",
    "market_neutral": "Nothing in this method depends on the market.",
}


@dataclass(frozen=True)
class Overlay:
    skill: str
    fit: str
    text: str
    services: tuple[str, ...] = ()
    """What Finbuzz itself can do of it."""

    @property
    def version(self) -> str:
        return f"india-{digest(self.text)[:8]}"


@cache
def _records() -> dict[str, dict]:
    loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
    found = {}
    for file in sorted(RECORDS.glob("*.yaml")):
        held = yaml.load(file.read_text(encoding="utf-8"), loader)  # noqa: S506
        found |= {r["id"]: r for r in held.get("skills", ())}
    return found


def purpose(name: str) -> str:
    """What the audit found the skill to do, in one sentence."""
    return " ".join(str(_records().get(name, {}).get("purpose", "")).split())


@cache
def overlay(name: str) -> Overlay | None:
    record = _records().get(name)
    if record is None:
        return None
    from finbuzz.services.registry import all_capabilities

    done = [c.id for c in all_capabilities().values() if f"skill:{name}" in c.items]
    parts = [
        ("Fit", FIT.get(record["india_status"], record["india_status"])),
        ("Do this for India", record["india_method"]),
        ("Data for India", record["india_data"]),
        ("American facts in the original that do not hold", _lines(record["us_assumptions"])),
        ("Done by these Finbuzz services", ", ".join(done)),
    ]
    text = "\n\n".join(f"{title}\n{said}" for title, said in parts if said)
    return Overlay(name, record["india_status"], text, tuple(done))


def _lines(said: list | str) -> str:
    return said if isinstance(said, str) else "\n".join(f"- {s}" for s in said)
