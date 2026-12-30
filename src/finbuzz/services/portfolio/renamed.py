"""Shares that changed their name after they were saved.

A portfolio keeps the names it was saved with. What is counted from it has the names of today, or
one share under two names would be two holdings, and a limit on its old name would read as kept.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from finbuzz.data.contracts import DataGap
from finbuzz.services.kit import CannotDo, Context
from finbuzz.services.portfolio.content import Draft


def names(ctx: Context, symbols: Iterable[str], market: str) -> dict[str, str]:
    """The name of today of each share that has another one now. Read once in a run."""
    asked = sorted({s for s in symbols if s})

    def look() -> dict[str, str]:
        made = {}
        for symbol in asked:
            try:
                now = ctx.data.instrument(symbol, market).symbol
            except DataGap:
                continue
            if now != symbol:
                made[symbol] = now
        return made

    return ctx.step("names", look) if asked else {}


def named_in(draft: Draft) -> set[str]:
    """Every symbol in it: of holdings, trades, payments, wished shares and limits."""
    return {
        *(r.symbol for r in draft.rows if not r.why),
        *(t.symbol for t in draft.trades if not t.why),
        *(i.symbol.upper() for i in draft.income),
        *(x.name.upper() for x in (*draft.targets, *draft.limits) if x.what == "symbol"),
    }


def today(draft: Draft, new: Mapping[str, str]) -> Draft:
    """The same draft with the names of today."""
    if not new:
        return draft

    def symbol(held):
        now = new.get(held.symbol.upper())
        return held.model_copy(update={"symbol": now}) if now else held

    def name(wish):
        now = new.get(wish.name.upper()) if wish.what == "symbol" else None
        return wish.model_copy(update={"name": now}) if now else wish

    return draft.model_copy(update={
        "rows": [r if r.why else symbol(r) for r in draft.rows],
        "trades": [t if t.why else symbol(t) for t in draft.trades],
        "income": list(map(symbol, draft.income)),
        "targets": list(map(name, draft.targets)), "limits": list(map(name, draft.limits)),
    })  # fmt: skip


def ideas(ctx: Context, show: str, market: str) -> list[dict]:
    """Ideas and trades of the journal in this market. It keeps the name of the day of each."""
    rows = [i for i in ctx.call("journal.ideas", show=show).data["ideas"]
            if i["market"] == market]  # fmt: skip
    new = names(ctx, (i["symbol"] for i in rows), market)
    return [i | {"symbol": new.get(i["symbol"], i["symbol"])} for i in rows]


def said(new: Mapping[str, str]) -> list[str]:
    return [f"{old} is called {now} now and counts under that name."
            for old, now in sorted(new.items())]  # fmt: skip


def refuse(typed: Iterable[str], new: Mapping[str, str]) -> None:
    """What a person types is compared by its name in many places, so it has to be the new one."""
    if old := sorted({s.upper() for s in typed} & new.keys()):
        both = ", and ".join(f"{s} is called {new[s]} now" for s in old)
        raise CannotDo(f"{both}. Enter the new name", "renamed")
