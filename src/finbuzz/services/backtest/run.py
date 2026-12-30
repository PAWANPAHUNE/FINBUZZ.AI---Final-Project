"""Backtest a strategy: what its rules would have done, from a saved name or a pasted file.

In this order, so that nothing wrong is ever saved: read the rules, find out which days are held
back, read the prices, check their rights, look for figures from the future, test, save.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Annotated
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb
from pydantic import AfterValidator, Field, StringConstraints

from finbuzz.core.identity import User
from finbuzz.data.order import over
from finbuzz.files import kinds
from finbuzz.files import store as files
from finbuzz.quant import cheats, engine, measures, spec, store, universe
from finbuzz.quant.engine import DayDone, Tested, rule_of
from finbuzz.quant.spec import BadStrategy, Strategy
from finbuzz.services import rights
from finbuzz.services.backtest import shown
from finbuzz.services.kit import Answer, CannotDo, Context, Given, capability
from finbuzz.services.risk.common import Positive
from finbuzz.services.saving import save

FIRST_TEST = 250
"""Trading days that the first test of a strategy needs. It fixes for good which days are held
back, and a fifth of less than a year would say nothing."""
JOINS = (
    "These rules are saved as a version of {}, because it has the same id or the very same rules. "
    "The days that are held back for it count for them too."
)
EXAMPLE = """\
id: above-the-200-day-average
title: Above the 200-day average
market: IN
universe:
  index: NIFTY50
params:
  slow: 200
enter: close > sma(close, slow)
rank_by: change(close, 120)
exit:
  when: close < sma(close, slow)
size:
  weight_percent: 10
limits:
  positions: 10
  most_in_one_percent: 10
rebalance: week
costs:
  broker: {flat: 20}
  slippage_bps: 5
"""


def is_file(text: str) -> bool:
    """A strategy file has more than one line, or the brackets of one. A name has neither."""
    return "\n" in text or text.startswith("{")


def _readable(text: str) -> str:
    """Refused while the form is still open, with every fault and its place."""
    if is_file(text):
        spec.read(text)
    return text


Rules = Annotated[
    str, StringConstraints(min_length=1, max_length=spec.MOST_TEXT), AfterValidator(_readable)
]


class TestInput(Given):
    __test__ = False  # Its name looks like a test to pytest.

    strategy: Rules = Field(
        description="The name of a strategy you saved, or the whole text of a strategy file",
        json_schema_extra={"widget": "long"},
    )
    start: date = Field(description="First day of the test")
    end: date = Field(description="Last day. The last fifth of the first test is held back")
    cash: Positive = Field(
        Decimal(1_000_000), description="Money at the beginning, in rupees or for US shares dollars"
    )


@capability(
    id="backtest.run", service=shown.SERVICE, title="Backtest a strategy",
    does="Tests the rules of a strategy on past prices, day by day after charges, and shows every "
         "trade, the worst fall and what was refused",
    items=("X-EM-2", "X-DIV-16", "X-AT-044", "N-30", "N-22", "N-16"),
    feature="backtest", slow=True,
    example={"strategy": EXAMPLE, "start": "2018-01-01", "end": "2023-12-29", "cash": 1_000_000},
)  # fmt: skip
def backtest(ctx: Context, given: TestInput) -> Answer:
    plan = ctx.step("strategy", lambda: _strategy(ctx, given))
    strategy = spec.build(plan["rules"])
    days, notes = _days(ctx, strategy, given.start, date.fromisoformat(plan["end"]))
    if plan["joins"]:
        notes = [JOINS.format(plan["name"]), *notes]
    back = ctx.step("held back", lambda: _held_back(ctx, plan, strategy, days))
    seen = [days[n] for n in range(*back["rows"])]
    prices = universe.load(ctx, strategy, seen[0], seen[-1])
    store.allowed(ctx, "derive")
    ctx.progress("Looking for figures from the future")
    if found := cheats.same_when_cut(strategy, prices):
        raise CannotDo(f"these prices would let the rules see the future, so there is no result: "
                       f"{'; '.join(found)}", "future_data")  # fmt: skip
    bill = universe.Charges(ctx, strategy)
    tested = engine.run(strategy, prices, cash=given.cash, bill=bill, on_day=_say(ctx))
    summary = measures.summary(tested, measures.index_returns(prices, tested.days))
    kept = _daily(ctx, strategy, tested)
    saved = _save(ctx, plan, strategy, days, back, tested, summary, kept)
    kept |= _orders(ctx, strategy, tested)  # Only now, so no result is seen without its try.
    test = shown.Test(strategy, prices, tested, summary, back, saved, bill, notes)
    return shown.answer(ctx, test, kept)


# Before the test


def _strategy(ctx: Context, given: TestInput) -> dict:
    """The rules and the name they are saved under. Fixed once, so a run that goes on tomorrow
    tests the same rules over the same days."""
    if is_file(given.strategy):
        strategy = _read(given.strategy)
        asked = strategy.title
        with ctx.space() as conn:
            name = _known_as(conn, strategy) or asked
    else:
        with ctx.space() as conn:
            newest = store.versions(conn, given.strategy)[-1]
            _, strategy = store.read_version(conn, newest["id"])
            name = _known_as(conn, strategy, newest["strategy_id"])
        asked = newest["name"]
    end = min(given.end, over(strategy.market, datetime.now(UTC)))
    if given.start >= end:
        raise CannotDo("the last day must be after the first one, and in the past")
    joins = name.lower() != asked.lower()
    return {"name": name, "joins": joins, "rules": spec.plain(strategy), "end": end}


def _read(text: str) -> Strategy:
    try:
        return spec.read(text)
    except BadStrategy as bad:
        raise CannotDo(f"this strategy cannot be tested: {bad}", "bad_strategy") from None


def _known_as(
    conn: psycopg.Connection, strategy: Strategy, asked: UUID | None = None
) -> str | None:  # fmt: skip
    """The name of the saved strategy that these rules belong to: one with the very same rules or
    the same `id`, and first of all one that has days held back. Another title or another name must
    not free those days. `asked` is the strategy a person named: it stays when it has its own."""
    rules = {k: v for k, v in spec.plain(strategy).items() if k not in ("id", "title")}
    row = conn.execute(
        "SELECT s.name, s.made_from FROM strategy_versions v "
        "JOIN strategies s ON s.id = v.strategy_id "
        "LEFT JOIN quant_holdouts h ON h.strategy_id = s.id "
        "WHERE v.digest = %(digest)s OR v.spec - 'id' - 'title' = %(rules)s "
        "OR v.spec ->> 'id' = %(id)s ORDER BY h.strategy_id IS NULL, "
        "(s.id = %(asked)s::uuid) IS TRUE DESC, v.digest = %(digest)s DESC, s.is_gone, "
        "v.spec - 'id' - 'title' = %(rules)s DESC, v.at DESC, s.name LIMIT 1",
        {"digest": spec.digest(strategy), "rules": Jsonb(rules), "id": strategy.id,
         "asked": asked},
    ).fetchone()  # fmt: skip
    return row and row["name"]


def _days(
    ctx: Context, strategy: Strategy, start: date, end: date
) -> tuple[list[date], list[str]]:  # fmt: skip
    def look() -> dict:
        found = ctx.data.trading_days(start, end, market=strategy.market)
        return {"days": list(found), "notes": list(getattr(found, "notes", ()))}

    held = ctx.step("days", look)
    return [date.fromisoformat(d) for d in held["days"]], held["notes"]


def _held_back(ctx: Context, plan: dict, strategy: Strategy, days: list[date]) -> dict:
    """The days that are held back, and the rows of those that are tested. Nothing is saved yet: a
    test that is refused later must not fix them for good."""
    with ctx.space() as conn:
        known = conn.execute(
            "SELECT 1 FROM quant_holdouts h JOIN strategies s ON s.id = h.strategy_id "
            "WHERE lower(s.name) = lower(%s)", (plan["name"],)
        ).fetchone()  # fmt: skip
        if known is None and len(days) < FIRST_TEST:
            raise CannotDo(
                f"the first test of a strategy needs at least {FIRST_TEST} trading days, about a "
                "year: its last fifth is held back for good, to check the strategy later on days "
                f"it never saw. These are {len(days)}", "too_short",
            )  # fmt: skip
        with conn.transaction(force_rollback=True):
            version = store.save_version(conn, plan["name"], strategy, made_by(ctx))
            first, last = store.holdout(conn, version["strategy_id"], days)
    before = sum(d < first for d in days)
    after = sum(d <= last for d in days)
    rows, other = (0, before), (after, len(days))
    if len(days) - after > before:
        rows, other = other, rows
    if rows[1] - rows[0] < store.LEAST_DAYS:
        raise CannotDo(
            f"{shown.on(first)} to {shown.on(last)} are held back for this strategy since its "
            f"first test, and only {rows[1] - rows[0]} other trading days are left in the period "
            f"you chose. At least {store.LEAST_DAYS} are needed", "held_back",
        )  # fmt: skip
    lost = days[slice(*other)]
    return {"first": first, "last": last, "rows": rows, "is_new": known is None,
            "is_after": days[rows[0]] > last,
            "not_tested": [lost[0], lost[-1], len(lost)] if lost else None}  # fmt: skip


def made_by(ctx: Context) -> store.MadeBy:
    return "designer" if ctx.run.row["kind"] == "gym" else "you"


# The test


def _say(ctx: Context):
    """One line for each half year."""
    said: list[tuple[int, bool]] = []

    def on_day(done: DayDone) -> None:
        now = done.day.year, done.day.month > 6
        if not said or said[-1] != now:
            said.append(now)
            ctx.progress(f"Testing {done.day:%B %Y}")

    return on_day


# After the test


def _daily(ctx: Context, strategy: Strategy, tested: Tested) -> dict[str, str]:
    """The file with the account of each day, which the count of the tries names."""
    changes = tested.returns
    daily = [[tested.days[0], tested.value[0], ""],
             *([d, v, f"{r:.10f}"] for d, v, r in
               zip(tested.days[1:], tested.value[1:], changes, strict=True))]  # fmt: skip
    return _kept(ctx, strategy, {"returns": (("day", "account", "change"), daily)})


def _orders(ctx: Context, strategy: Strategy, tested: Tested) -> dict[str, str]:
    trades = [[t.symbol, t.opened.day, _short(t.opened.price), t.closed.day,
               _short(t.closed.price), _short(t.quantity), _short(t.gross), _short(t.charges),
               _short(t.net)] for t in tested.trades]  # fmt: skip
    orders = [[f.day, f.order.symbol, f.order.side, rule_of(f.order), f.quantity, f.price,
               f.bill.total] for f in tested.fills]  # fmt: skip
    return _kept(ctx, strategy, {
        "trades": (("share", "bought", "price", "sold", "price sold", "shares", "before charges",
                    "charges", "after charges"), trades),
        "orders": (("day", "share", "side", "rule", "shares", "price", "charges"), orders),
    })  # fmt: skip


def _kept(ctx: Context, strategy: Strategy, tables: dict[str, tuple]) -> dict[str, str]:
    """The id of each file by what it holds. None when a source does not allow keeping its data."""
    if not ctx.may("store"):
        return {}
    ctx.progress("Writing the files")
    return {name: _keep(ctx, f"{strategy.id}-{name}-{str(ctx.run.id)[:8]}.csv", *held)
            for name, held in tables.items()}  # fmt: skip


def _short(value: Decimal) -> str:
    """After a split of 3 for 1 the price of one share has no end."""
    return f"{round(value, 6).normalize():f}"


def _keep(ctx: Context, name: str, header: Iterable[str], rows: Iterable[Iterable]) -> str:
    """Saved once. A run that goes on finds the file that it already saved."""
    name = f"{ctx.prefix.replace(':', '-')}{name}"
    with ctx.space() as conn:
        old = conn.execute(
            "SELECT id FROM files WHERE run_id = %s AND name = %s ORDER BY created_at LIMIT 1",
            (ctx.run.id, files.clean_name(name)),
        ).fetchone()
    if old:
        return str(old["id"])
    text = io.StringIO()
    csv.writer(text, lineterminator="\n").writerows([header, *rows])
    owner = User(ctx.user_id, ctx.tenant_id, "", ctx.user_class)
    try:
        made = files.save(ctx.db, owner, name, text.getvalue().encode(), run_id=ctx.run.id,
                          made_from=rights.saved(ctx.sources.values()))  # fmt: skip
    except kinds.Refused as full:
        raise CannotDo(str(full), "no_room") from None
    return str(made.id)


def _save(
    ctx: Context, plan: dict, strategy: Strategy, days: list[date], back: dict, tested: Tested,
    summary: dict, kept: dict[str, str],
) -> dict:  # fmt: skip
    """The version, the days that are held back, and one try, together or not at all."""
    first, last = (date.fromisoformat(back[name]) for name in ("first", "last"))
    # Where nothing may be kept, the try still counts, only without its figures.
    held = summary if ctx.may("store") else {store.SHARPE: None}

    def do(conn: psycopg.Connection, key: str) -> dict:
        version = store.save_version(conn, plan["name"], strategy, made_by(ctx))
        if store.holdout(conn, version["strategy_id"], days) != (first, last):
            raise CannotDo("another test of this strategy was saved at the same moment and holds "
                           "back other days. Start this one again", "held_back")  # fmt: skip
        params = {"cash": tested.opening, "params": strategy.params}
        row = store.count_try(
            conn, key, version["id"], "test", params, tested.days[0], tested.days[-1], held,
            kept.get("returns"), ctx.run.id,
        )  # fmt: skip
        return {"try_id": row["id"], "version_id": version["id"], "version": version["version"],
                "name": version["name"], "of_family": store.tries(conn, row["family"]),
                "of_all": store.tries(conn)}  # fmt: skip

    try:
        return save(ctx, "test", do)
    except CannotDo as why:
        if not kept:
            raise
        # Only a person may delete a file, so the one that is written already is named.
        raise CannotDo(f"{why}. The file with the daily values of this test stays under Files. "
                       "Its test is not counted, so please delete it there",
                       why.reason_code) from None  # fmt: skip
