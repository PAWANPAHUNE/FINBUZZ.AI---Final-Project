"""The days that no test of a strategy may use, looked at once.

The first look is worth something because nobody could choose the rules by it. Every later look is
worth nothing: whoever has seen the days has chosen with them in mind. So a look is written down
for good, a second one gives the same result with `first_look` false, and a new version of the
strategy, its copy under another name or a file with the same `id` gets no fresh look either
(`store.look_at_holdout`). Nor does a new file with a new `id` whose rules differ only in their
numbers (`_alike`).
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from datetime import date
from decimal import Decimal
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from finbuzz.quant import engine, measures, spec, store
from finbuzz.quant.engine import Charge
from finbuzz.quant.prices import Prices
from finbuzz.quant.robust import Ran, average_share, beyond, day_ratio, grown, ratio
from finbuzz.quant.spec import Strategy
from finbuzz.services.kit import CannotDo, Context


@dataclass(frozen=True)
class Unseen:
    try_id: int
    first_look: bool
    start: date
    end: date
    days: int
    change: float
    trades: int
    sharpe: float | None
    worst_fall: float | None
    average: float
    """The change of the average share on the same days."""
    ahead: float | None
    """The change without the part that goes along with the average share."""
    index: float | None
    promised: tuple[float, float] | None
    """The range that the tested days made likely for so many days, 95 of 100."""
    panel: str = "PASS"
    """What `data.panel` said about the prices of these days."""
    left_out: tuple[str, ...] = ()
    others: bool = False
    """Other strategies had used some of these days before."""

    @property
    def as_promised(self) -> bool | None:
        return None if self.promised is None else self.change >= self.promised[0]


def held_back(conn: psycopg.Connection, strategy_id: UUID) -> tuple[date, date]:
    row = conn.execute(
        "SELECT start_day, end_day FROM quant_holdouts WHERE strategy_id = %s", (strategy_id,)
    ).fetchone()
    if row is None:
        raise CannotDo("no days are held back for this strategy yet. Its first backtest does that",
                       "not_tested", "missing")  # fmt: skip
    return row["start_day"], row["end_day"]


def was_seen(conn: psycopg.Connection, strategy_id: UUID, strategy: Strategy) -> bool:
    """Whether anything that belongs to this strategy has used the days already: by the same rule
    as `store.look_at_holdout`, or the same rules with other numbers under any name. Asked before
    a look, so that a person can still say no."""
    begin, end = held_back(conn, strategy_id)
    plain = spec.plain(strategy)
    rules = {k: v for k, v in plain.items() if k not in ("id", "title")}
    return _alike(conn, begin, end, plain) or conn.execute(
        "SELECT EXISTS (SELECT 1 FROM quant_tries t LEFT JOIN strategy_versions v "
        "ON v.id = t.version_id WHERE t.start_day <= %(end)s AND t.end_day >= %(begin)s "
        "AND (t.family = %(family)s OR v.strategy_id = %(strategy)s "
        "OR v.spec - 'id' - 'title' = %(rules)s)) AS seen",
        {"begin": begin, "end": end, "family": strategy.id, "strategy": strategy_id,
         "rules": Jsonb(rules)},
    ).fetchone()["seen"]  # fmt: skip


def _alike(conn: psycopg.Connection, begin: date, end: date, plain: dict) -> bool:
    """Copied to a new file, one number changed: the days are known all the same."""
    rows = conn.execute(
        "SELECT * FROM strategy_versions WHERE id IN (SELECT version_id FROM quant_tries "
        "WHERE start_day <= %s AND end_day >= %s)", (end, begin),
    )  # fmt: skip
    mine = _shape(plain)
    return any(_shape(row["spec"]) == mine for row in rows)


def _shape(plain: Mapping[str, object]) -> str:
    """The rules without any number. The shares and the costs do not make rules others."""
    held = {k: plain.get(k) for k in ("market", "enter", "exit", "rank_by", "signals")}
    held["params"] = sorted(plain.get("params") or {})
    return re.sub(r"(?<![A-Za-z_\d])\d+(\.\d+)?", "#", json.dumps(held, sort_keys=True))


def by_others(conn: psycopg.Connection, strategy_id: UUID) -> bool:
    """Whether another strategy has used some of these days. Nobody can say whether these rules
    were written with that in mind, so a person is told."""
    begin, end = held_back(conn, strategy_id)
    return conn.execute(
        "SELECT EXISTS (SELECT 1 FROM quant_tries t JOIN strategy_versions v "
        "ON v.id = t.version_id WHERE t.start_day <= %s AND t.end_day >= %s "
        "AND v.strategy_id <> %s) AS seen", (end, begin, strategy_id),
    ).fetchone()["seen"]  # fmt: skip


def look(
    ctx: Context, conn: psycopg.Connection, strategy_id: UUID, version_id: UUID,
    strategy: Strategy, prices: Prices, bill: Charge, cash: Decimal, *,
    promised: tuple[float, float] | None = None,
) -> Unseen:  # fmt: skip
    """`prices`: the test part of them must be exactly the days that are held back. The same
    version with the same money is not run again: what was seen then is shown again."""
    begin, end = held_back(conn, strategy_id)
    days = prices.days[prices.first :]
    if not days or days[0] != begin or days[-1] != end:
        raise ValueError("these are not the days that are held back for this strategy")
    if old := kept(conn, strategy_id, version_id, cash):
        return old
    summary = _figures(engine.run(strategy, prices, cash=cash, bill=bill), prices, promised)
    summary |= {"alike": was_seen(conn, strategy_id, strategy),
                "others": by_others(conn, strategy_id)}  # fmt: skip
    may_keep = ctx.may("store")
    row = store.count_try(
        conn, _key(version_id, begin, end, cash), version_id, "holdout",
        {"cash": cash, "params": strategy.params}, begin, end,
        summary if may_keep else {store.SHARPE: None, "alike": summary["alike"]}, None, ctx.run.id,
    )  # fmt: skip
    is_first = store.look_at_holdout(conn, strategy_id, version_id, row["id"])
    # A row that was there before belongs to an earlier look, unless this run was only stopped.
    return _made(row["id"], is_first and row["run_id"] == ctx.run.id, begin, end, summary)


def kept(
    conn: psycopg.Connection, strategy_id: UUID, version_id: UUID, cash: Decimal
) -> Unseen | None:  # fmt: skip
    """The look that this version had, marked as seen before. None when it had none, or when the
    terms of a source did not allow keeping its figures."""
    begin, end = held_back(conn, strategy_id)
    row = conn.execute(
        "SELECT * FROM quant_tries WHERE key = %s", (_key(version_id, begin, end, cash),)
    ).fetchone()
    if row is None or "change" not in row["summary"]:
        return None
    return _made(row["id"], False, begin, end, row["summary"])


def first(conn: psycopg.Connection, strategy_id: UUID, version_id: UUID) -> Unseen | None:
    """What this version did on days that nobody had seen. None when it never looked, when its
    look was not the first of all, or when nothing of it was kept."""
    seen = shown(conn, strategy_id, version_id)
    return seen if seen and seen.first_look else None


def spent(
    conn: psycopg.Connection, strategy_id: UUID, version_id: UUID, strategy: Strategy
) -> tuple[bool, float | None, bool | None] | None:  # fmt: skip
    """What a check of this version has to know of the unseen days, for `verdict.Parts`. None as
    long as they are unseen. When something else had the first look, only that is told."""
    if own := first(conn, strategy_id, version_id):
        return True, own.ahead, own.as_promised
    return (False, None, None) if was_seen(conn, strategy_id, strategy) else None


def was_looked_at(conn: psycopg.Connection, strategy_id: UUID) -> bool:
    """Also when the terms of a source did not allow keeping what was seen."""
    return conn.execute(
        "SELECT EXISTS (SELECT 1 FROM quant_holdout_looks WHERE strategy_id = %s) AS seen",
        (strategy_id,),
    ).fetchone()["seen"]


def shown(conn: psycopg.Connection, strategy_id: UUID, version_id: UUID) -> Unseen | None:
    """The oldest look of this version that is kept. Reading it changes nothing: asked again for
    the same try, the store says the same."""
    row = conn.execute(
        "SELECT * FROM quant_tries WHERE kind = 'holdout' AND version_id = %s "
        "AND summary ? 'change' ORDER BY id LIMIT 1",
        (version_id,),
    ).fetchone()
    if row is None:
        return None
    is_first = store.look_at_holdout(conn, strategy_id, version_id, row["id"])
    return _made(row["id"], is_first, row["start_day"], row["end_day"], row["summary"])


def _key(version_id: UUID, begin: date, end: date, cash: Decimal) -> str:
    return f"holdout:{version_id}:{begin}:{end}:{cash.normalize():f}"


def _figures(
    tested: engine.Tested, prices: Prices, promised: tuple[float, float] | None
) -> dict:  # fmt: skip
    ran, average = Ran.of(tested), average_share(prices)
    line, over = ran.returns[1:], average[1:]
    left = beyond(line, over)
    shown = measures.summary(tested, measures.index_returns(prices, tested.days))
    return {
        store.SHARPE: day_ratio(line), "days": len(ran.days), "change": ran.change,
        "trades": ran.trades, "sharpe": ratio(line), "worst_fall": shown["worst_fall"],
        "average": grown(over), "ahead": left and grown(left.returns),
        "index": shown["index_change"], "promised": promised,
        "panel": prices.panel.status, "left_out": list(prices.left_out),
    }  # fmt: skip


def _made(
    try_id: int, is_first: bool, begin: date, end: date, summary: Mapping[str, object]
) -> Unseen:  # fmt: skip
    is_first = is_first and not summary.get("alike")
    told = {k: v for k, v in summary.items() if k in Unseen.__dataclass_fields__}
    told |= {"promised": told["promised"] and tuple(told["promised"]),
             "left_out": tuple(told["left_out"])}  # fmt: skip
    return Unseen(try_id=try_id, first_look=is_first, start=begin, end=end, **told)


def plain(seen: Unseen) -> dict:
    return {**asdict(seen), "as_promised": seen.as_promised}
