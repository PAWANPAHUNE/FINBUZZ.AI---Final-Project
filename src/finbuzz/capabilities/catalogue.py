"""Every item Finbuzz will have, read from a file that `guides.build` generates."""

from __future__ import annotations

from functools import cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, TypeAdapter

FILE = Path(__file__).with_name("catalogue.json")
Status = Literal["planned", "built", "tested", "verified"]


class Item(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    key: str
    name: str
    does: str
    inventory: Literal["upstream", "added", "ideas"]
    service: str
    part: int
    india: Literal["full", "part", "paid", "us", "us-paid"]
    note: str
    status: Status


@cache
def items() -> dict[str, Item]:
    found = TypeAdapter(list[Item]).validate_json(FILE.read_bytes())
    return {i.key: i for i in found}


NOT_PART = frozenset({"X-PF-09"})
"""The server for other programs is no part of this Finbuzz (founder, 2026-12-26), so no list offers
it. It stays in the inventory, where nothing is left out."""


def search(
    q: str = "", inventory: str = "", service: str = "", part: int | None = None
) -> list[Item]:
    words = q.lower().split()

    def fits(item: Item) -> bool:
        text = f"{item.key} {item.name} {item.does} {item.service}".lower()
        return (
            item.key not in NOT_PART
            and all(w in text for w in words)
            and inventory in ("", item.inventory)
            and service in ("", item.service)
            and part in (None, item.part)
        )

    return [i for i in items().values() if fits(i)]
