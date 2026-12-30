"""Whose news it is, and headlines that may be shown."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from urllib.parse import urlsplit

from finbuzz.data.company_names import Company, company
from finbuzz.data.contracts import DataGap, NewsItem
from finbuzz.finance.stories import LONGEST, Told
from finbuzz.services.kit import CannotDo, Context
from finbuzz.services.saving import local_day
from finbuzz.services.theses import store

SERVICE = "News, Earnings & Catalysts"
MOST = 25
"""Shares asked for in one run. The news source is asked once for each of them."""
BY_RULE = ("Kind and tone come from fixed lists of words, not from a model. Read the story before "
           "you rely on them.")  # fmt: skip
HEADLINES = ("You see the headlines as they were told, each with its link, and weights worked out "
             "by fixed rules. No model writes about them: a sentence of a model can turn a "
             "headline round, and code cannot tell.")  # fmt: skip


def followed(ctx: Context, asked: Sequence[str]) -> tuple[list[str], str]:
    """The shares asked for, or else those of the trade ideas that are waiting or open."""
    if asked:
        names = list(dict.fromkeys(asked))
        said = ""
    else:
        with ctx.space() as conn:
            held = store.listing(conn)
        ctx.own("your trade ideas")
        names = list(
            dict.fromkeys(r["symbol"] for r in held if r["market"] == "IN" and _is_live(r))
        )
        said = "The shares are those of your trade ideas that are waiting or open."
    if not names:
        raise CannotDo("name a share, or save a trade idea first", "no_shares", "missing")
    if len(names) > MOST:
        said = f"{said} Only the first {MOST} of {len(names)} shares are read.".strip()
    return names[:MOST], said


def known_on(on: date | None) -> date | None:
    """A look at today sees all there is. Only a look at the past hides what came later."""
    return on if on and on < local_day("IN") else None


def _is_live(row: dict) -> bool:
    return row["status"] in (*store.WAITING, *store.OPEN)


def companies_of(ctx: Context, names: Sequence[str]) -> list[Company]:
    """Each share with the ways a headline may name it."""
    found = []
    for name in names:
        try:
            official = ctx.data.instrument(name, "IN").name
        except DataGap:
            official = ""
        found.append(company(name, official))
    return found


def told(item: NewsItem) -> Told:
    """A headline is somebody else's text: one line, not too long, and a web address or none."""
    title = " ".join(item.title.split())
    link = item.link if urlsplit(item.link).scheme in ("http", "https") else ""
    who = item.publisher or urlsplit(link).hostname or item.source.provider
    return Told(
        title[: LONGEST - 1] + "…" if len(title) > LONGEST else title, link, item.published_at,
        who, item.symbols, item.kind, timed=item.timed, text=item.text,
    )  # fmt: skip
