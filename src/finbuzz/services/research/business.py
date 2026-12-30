"""What a company does, for shares whose source names no sector: the sector index it stands in."""

from __future__ import annotations

from datetime import date

from finbuzz.data.contracts import DataGap
from finbuzz.services.kit import Context

OF_INDEX = {
    "NIFTYPSUBANK": ("Financial Services", "Public sector banks"),
    "NIFTYBANK": ("Financial Services", "Banks"),
    "NIFTYIT": ("Information Technology", "IT companies"),
    "NIFTYPHARMA": ("Healthcare", "Pharmaceuticals"),
    "NIFTYAUTO": ("Automobile and Auto Components", "Automobiles and parts"),
    "NIFTYFMCG": ("Fast Moving Consumer Goods", "FMCG"),
    "NIFTYMETAL": ("Metals & Mining", "Metals"),
    "NIFTYREALTY": ("Realty", "Property"),
    "NIFTYMEDIA": ("Media, Entertainment & Publication", "Media"),
}
"""Sectors in the words of NSE. The first index that holds a share names it."""
SAID = "Where no source names the business, the Nifty sector index that holds the share does."


def by_index(ctx: Context, day: date) -> dict[str, tuple[str, str]]:
    """Sector and kind of business of every share that was in a sector index on that day."""
    found: dict[str, tuple[str, str]] = {}
    for index, kind in OF_INDEX.items():
        try:
            for member in ctx.data.members(index, day):
                found.setdefault(member.symbol, kind)
        except DataGap:
            continue
    return found
