"""One name for one share: a list may write INFY, Infosys Limited or its ISIN."""

from __future__ import annotations

import re

from finbuzz.data.contracts import DataGap, Instrument
from finbuzz.services.kit import CannotDo, Context

ISIN = re.compile(r"^[A-Z]{2}[0-9A-Z]{9}\d$")
Lists = dict[str, dict[str, float]]


def same_names(ctx: Context, lists: Lists) -> tuple[Lists, dict[str, str], list[str]]:
    """The lists by ISIN, how each ISIN was written, and the shares that could not be matched.

    A share that nobody knows is matched by its text. If it is not in every list, another list may
    hold it under another name, so the caller has to say so.
    """
    called: dict[str, str] = {}
    known: dict[str, str] = {}
    for text in {t for held in lists.values() for t in held}:
        if ISIN.match(text):
            known[text] = text
        elif found := _share(ctx, text):
            known[text] = found.isin.upper()
            called[found.isin.upper()] = found.symbol
    made: Lists = {}
    for fund, held in lists.items():
        made[fund] = {}
        for text, part in held.items():
            name = known.get(text, text)
            if name in made[fund]:
                raise CannotDo(f"{called.get(name, name)} is twice in the list of {fund}: once as "
                               f"{text}", "twice")  # fmt: skip
            made[fund][name] = part
    strange = sorted({t for held in made.values() for t in held if t not in known.values()
                      and not all(t in other for other in made.values())})  # fmt: skip
    return made, called, strange


def said(ctx: Context, called: dict[str, str], name: str) -> str:
    """INFY and not INE009A01021, where the symbol is known."""
    if name in called or not ISIN.match(name):
        return called.get(name, name)
    found = _find(ctx, name)
    return found.symbol if found else name


def _share(ctx: Context, text: str) -> Instrument | None:
    try:
        found = ctx.data.instrument(text, "IN")
    except DataGap:
        found = _find(ctx, text)
    return found if found and found.isin else None


def _find(ctx: Context, text: str) -> Instrument | None:
    """Only when a single share answers to it."""
    try:
        found = {i.symbol: i for i in ctx.data.find(text, "IN")}
    except DataGap:
        return None
    return next(iter(found.values())) if len(found) == 1 else None
