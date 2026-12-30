"""What each outside source gives and what its terms allow (sources.yaml)."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime
from functools import cache
from pathlib import Path
from typing import get_args

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator

from finbuzz.core.contracts import Rights, SourceRef, Use

FILE = Path(__file__).with_name("sources.yaml")


class Choice(BaseModel):
    """Uses the founder decided on, and when."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    uses: tuple[Use, ...] = ()
    since: date | None = None


class Source(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str
    title: str
    gives: str
    terms: str = Field(pattern=r"^https://")
    checked: date
    says: str
    allowed: tuple[Use, ...]
    by_founder: Choice = Choice()
    needs: tuple[str, ...] = ()
    ask_first: bool = False
    part_of: str = ""
    """The source whose data this is. It has a switch and a pace of its own, but no rights."""
    unused: bool = False
    open: dict[str, tuple[str, ...]]
    pace: float = 1.0
    tried: date | None

    @field_validator("allowed")
    @classmethod
    def _no_doubles(cls, uses: tuple[Use, ...]) -> tuple[Use, ...]:
        if len(set(uses)) != len(uses):
            raise ValueError("a use is listed twice")
        return uses

    @property
    def rights(self) -> Rights:
        """What nobody confirmed stays False."""
        uses = {*self.allowed, *self.by_founder.uses}
        return Rights(**{use: use in uses for use in get_args(Use)})

    @property
    def stored(self) -> bool:
        return self.rights.store

    def missing(self, settings: object) -> list[str]:
        """The settings this source still needs, as they are written in .env."""
        return [n.upper() for n in self.needs if not secret(settings, n)]


def secret(settings: object, name: str) -> str:
    held = getattr(settings, name)
    return held.get_secret_value().strip() if hasattr(held, "get_secret_value") else str(held)


@cache
def sources() -> Mapping[str, Source]:
    raw = yaml.safe_load(FILE.read_text(encoding="utf-8"))
    return {name: Source(name=name, **about) for name, about in raw.items()}


def hosts() -> dict[str, tuple[Source, ...]]:
    """Every host the fetch program may reach, and whose it is. Two sources may share one."""
    found: dict[str, tuple[Source, ...]] = {}
    for held in sources().values():
        for host in held.open:
            found[host] = (*found.get(host, ()), held)
    return found


def neighbours(name: str) -> list[str]:
    """Itself, and every source on one of its hosts. A refusal there is meant for all of them."""
    mine = set(sources()[name].open)
    return [s.name for s in sources().values() if s.name == name or mine & set(s.open)]


def pace(host: str) -> float:
    """The slowest one counts for everybody on that host."""
    return max(s.pace for s in hosts()[host])


def owner(host: str, path: str) -> Source | None:
    """Whose address it is. "/" opens the front page only, anything else all that begins so."""
    return next(
        (s for s in hosts().get(host, ()) for p in s.open[host]
         if (path == p if p == "/" else path.startswith(p))),
        None,
    )  # fmt: skip


def ref(
    source: str, dataset: str, retrieved_at: datetime, digest: str = "", *,
    ai_allowed: bool = False,
) -> SourceRef:  # fmt: skip
    """`ai_allowed`: the user let this source go to a hosted model, at their own risk."""
    held = sources()[source]
    rights, licence = held.rights, f"{source}:{held.checked}"
    if ai_allowed and not rights.ai_process:
        rights, licence = rights.model_copy(update={"ai_process": True}), f"{licence}+your-choice"
    return SourceRef(
        provider=source, dataset=dataset, retrieved_at=retrieved_at, licence_id=licence,
        rights=rights, hash=digest,
    )  # fmt: skip
