"""Is a backtest more than luck? And the one look at the days that no test has used.

Code says the word, by the fixed rules of `quant.robust.verdict`: most prices may not go to a
model, and no model should weigh this. Every variation that runs here is counted as a try before
the chance of luck is worked out, because whoever sees 40 variations has seen 40 results. Doubled
costs and later first days are not counted: nobody can choose them as better rules.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
from dataclasses import dataclass, replace
from datetime import date, timedelta
from typing import Any
from uuid import UUID

import numpy as np
import psycopg

from finbuzz.files import store as files
from finbuzz.quant import spec, store
from finbuzz.quant.robust import (
    Ran,
    beyond,
    day_ratio,
    grown,
    luck,
    ratio,
    regimes,
    stress,
    unseen,
    walk,
    yearly,
)
from finbuzz.quant.robust.numbers import dials
from finbuzz.quant.robust.regimes import Regime
from finbuzz.quant.robust.unseen import Unseen
from finbuzz.quant.robust.verdict import Parts, Verdict, judge
from finbuzz.quant.robust.walk import Walked
from finbuzz.quant.spec import Strategy, index_of
from finbuzz.quant.universe import Charges, load
from finbuzz.services.backtest import again, shown
from finbuzz.services.backtest import robust_shown as page
from finbuzz.services.backtest.again import Chosen, Which
from finbuzz.services.backtest.robust_shown import Checked
from finbuzz.services.backtest.run import _kept
from finbuzz.services.kit import Answer, CannotDo, Context, capability, plain
from finbuzz.services.saving import ask_first, save

ABOUT = {"service": shown.SERVICE, "feature": "backtest", "slow": True}
OLDER = timedelta(days=430)
"""The index is read this much further back, so that each day of the test has its kind of market."""
CHECK = "check"
"""The key in the summary of a try under which the parts of a whole check are kept."""
# The check


@capability(
    id="backtest.robust", title="Is it more than luck?",
    does="Checks a finished backtest: other numbers, twice the costs, other first days, days not "
         "learned from, kinds of market, and how likely luck is after everything you tried",
    items=("N-19", "X-AF-3", "X-AT-045", "X-CV-3", "X-DIV-15"),
    example={"strategy": "Above the 200-day average"}, **ABOUT,
)  # fmt: skip
def robust(ctx: Context, given: Which) -> Answer:
    test = again.chosen(ctx, given)
    held = dials(test.strategy)
    combos, moves = walk.choices(test.strategy), stress.nudges(held)
    others = (*combos, *(m.strategy for m in moves))
    count = len({spec.digest(s) for s in others}) + walk.FOLDS + stress.STARTS + 1
    ran: list[int] = []

    def on_run() -> None:
        ran.append(1)
        ctx.progress(f"Variation {len(ran)} of about {count}")

    now = again.tested(ctx, test, others, on_run)
    bench, average = now.bench, now.average[1:]
    walked, short = _walk(test, bench)
    checked = Checked(
        base=bench.run(), average=average, walked=walked, short=short,
        nudged=stress.nudged(bench, held), unmoved=held.unnamed,
        doubled=stress.doubled_costs(bench), later=stress.later_start(bench),
        regimes=_regimes(ctx, test, now),
        days=now.prices.days[now.prices.first :], panel=now.prices.panel.status,
        picked=bool(test.strategy.universe.symbols),
        missing=tuple(now.prices.left_out), changed=now.changed,
    )  # fmt: skip
    return _said(ctx, test, checked)


def _walk(test: Chosen, bench) -> tuple[Walked | None, str]:
    try:
        return walk.walk_forward(test.strategy, bench.prices, bench.bill, cash=test.cash,
                                 bench=bench), ""  # fmt: skip
    except CannotDo as why:
        if why.reason_code != "too_short":
            raise
        return None, why.reason


def _regimes(ctx: Context, test: Chosen, now: again.Test) -> dict[str, Regime]:
    ctx.progress("Sorting the days by the kind of market")
    prices, name = now.prices, index_of(test.strategy)

    def look() -> dict:
        until = prices.days[0] - timedelta(1)
        found, _ = ctx.data.many_bars(
            [name], until - OLDER, until, market=test.strategy.market, known_on=test.end
        )
        return {"closes": [r.close for r in found[name].rows] if name in found else []}

    older = ctx.step("older index", look)["closes"]
    line, average = now.bench.run().returns, now.average
    left = beyond(line, average)
    return regimes.by_regime(
        line, np.r_[older, prices.index_close], average, left.returns if left else None
    )


# Counting and judging


def _said(ctx: Context, test: Chosen, found: Checked) -> Answer:
    parts = _parts(test, found)
    shapes = luck.shapes(found.line, found.average)
    kept = _daily(ctx, test, found)
    save(ctx, "tries", lambda conn, _: _count(ctx, conn, test, found, parts, shapes, kept))
    ctx.progress("Working out the chance of luck")
    lines = [t.ran.returns[1:] for t in found.walked.tried] if found.walked else []
    with ctx.space() as conn:
        chance = luck.chance(found.line, conn, average=found.average, others=lines,
                             own=test.family)  # fmt: skip
        spent = unseen.spent(conn, test.strategy_id, test.version_id, test.strategy)
        looks = looks_of(conn, test.strategy_id)
    parts = replace(parts, chance=chance.chance, unseen=spent)
    return page.answer(test, found, parts, judge(parts), chance, looks, kept)


def looks_of(conn: psycopg.Connection, strategy_id: UUID) -> list[Unseen]:
    """What each version that looked at the unseen days saw. Only one can be the first."""
    rows = conn.execute(
        "SELECT id FROM strategy_versions WHERE strategy_id = %s", (strategy_id,)
    ).fetchall()  # fmt: skip
    seen = [unseen.shown(conn, strategy_id, row["id"]) for row in rows]
    return sorted((s for s in seen if s), key=lambda s: s.try_id)


def _parts(test: Chosen, found: Checked) -> Parts:
    walked, average = found.walked, np.r_[0.0, found.average]
    return Parts(
        trades=found.base.trades, years=test.years, change=found.base.change,
        yearly=yearly(found.line), chance=None,
        doubled=(found.doubled.change, _ahead(found.doubled.returns[1:], found.average)),
        nudged=[(m.ran.change, yearly(m.ran.returns[1:])) for m in found.nudged],
        later=[one.ran.change for one in found.later],
        walked=walked and (walked.change, _ahead(walked.returns, average[slice(*walked.rows)]),
                           walked.after, walked.before),
        regimes=[r.ahead for r in found.regimes.values()], panel=found.panel, picked=found.picked,
        unmoved=found.unmoved,
    )  # fmt: skip


def _ahead(line: np.ndarray, average: np.ndarray) -> float | None:
    left = beyond(line, average)
    return left and grown(left.returns)


def _count(
    ctx: Context, conn: psycopg.Connection, test: Chosen, found: Checked, parts: Parts,
    shapes: tuple[luck.Shape | None, luck.Shape | None], kept: dict[str, str],
) -> dict:  # fmt: skip
    """One try for each other set of numbers, whichever part of the check ran it first, and one
    for the walk, which keeps the parts of the whole check for the evidence page. All together or
    none. The key is what was run, so pressing twice counts nothing twice."""
    begin, end = found.days[0], found.days[-1]
    may_keep, of = ctx.may("store"), {"cash": test.cash, "of": test.try_id}

    def put(key: str, kind: store.Kind, params: dict, start: date, summary: dict,
            file: str | None = None) -> dict:  # fmt: skip
        return store.count_try(
            conn, key, test.version_id, kind, params, start, end,
            summary if may_keep else {store.SHARPE: None}, file, ctx.run.id, family=test.family,
        )  # fmt: skip

    def variation(kind: store.Kind, strategy: Strategy, ran: Ran) -> None:
        put(f"set:{spec.digest(strategy)}:{begin}:{end}:{test.cash.normalize():f}", kind,
            {**of, "params": strategy.params, "exit": _exit(strategy)}, begin,
            {store.SHARPE: day_ratio(ran.returns[1:]), "change": ran.change,
             "sharpe": ratio(ran.returns[1:]), "trades": ran.trades})  # fmt: skip

    walked = found.walked
    for one in walked.tried[1:] if walked else ():  # The first is the test itself.
        variation("walk", one.strategy, one.ran)
    for one in found.nudged:
        variation("tune", one.nudge.strategy, one.ran)
    held = {
        "parts": plain(parts.plain()), "shapes": [s and list(s) for s in shapes],
        "days": len(found.line),
    }  # fmt: skip
    summary = {
        store.SHARPE: walked and day_ratio(walked.returns),
        "sharpe": walked and walked.after, "change": walked and walked.change, CHECK: held,
    }  # fmt: skip
    start = found.days[walked.rows[0]] if walked else begin
    row = put(f"check:{test.try_id}:{_seal(held)}", "walk", {**of, "folds": walk.FOLDS}, start,
              summary, kept.get("check"))  # fmt: skip
    return {"id": row["id"]}


def _exit(strategy: Strategy) -> dict:
    return {k: v for k, v in spec.plain(strategy).get("exit", {}).items() if k != "when"}


def _seal(held: dict) -> str:
    return hashlib.sha256(json.dumps(held, sort_keys=True).encode()).hexdigest()[:16]


def _daily(ctx: Context, test: Chosen, found: Checked) -> dict[str, str]:
    """What every figure of the check can be worked out from again, by anybody."""
    walked, begin = found.walked, found.walked.rows[0] if found.walked else len(found.days)
    stitched = np.r_[np.full(begin, np.nan), walked.returns if walked else []]
    rows = [
        [day, *("" if np.isnan(v) else f"{v:.10f}" for v in values)]
        for day, *values in zip(found.days, found.base.returns, np.r_[0.0, found.average],
                                found.doubled.returns, stitched, strict=True)
    ]  # fmt: skip
    header = ("day", "change", "average share", "with doubled costs", "days not learned from")
    return _kept(ctx, test.strategy, {"check": (header, rows)})


@dataclass(frozen=True)
class Judged:
    """A check that was made earlier, with the chance of luck after everything tried until now."""

    try_id: int
    """Of the backtest that was checked."""
    at: str
    parts: Parts
    verdict: Verdict
    chance: luck.Chances
    seen: Unseen | None
    """The look at the unseen days, when this version had the first one."""
    start: date
    end: date


def judged(
    conn: psycopg.Connection, strategy_id: UUID, version_id: UUID, strategy: Strategy,
    tries: luck.Tries,
) -> list[Judged]:  # fmt: skip
    """The newest check of each backtest of a version, the newest backtest first. A check of one
    backtest says nothing about another one with other days or other money."""
    rows = conn.execute(
        "SELECT * FROM quant_tries WHERE version_id = %s AND kind = 'walk' AND summary ? %s "
        "ORDER BY id", (version_id, CHECK),
    ).fetchall()  # fmt: skip
    newest = {row["params"]["of"]: row for row in rows}
    seen = unseen.first(conn, strategy_id, version_id)
    spent = unseen.spent(conn, strategy_id, version_id, strategy) if rows else None
    days = {row["id"]: row for row in conn.execute(
        "SELECT * FROM quant_tries WHERE id = ANY(%s)", (list(newest),)
    )}  # fmt: skip
    return [_judge(newest[n], days[n], seen, spent, tries) for n in sorted(newest, reverse=True)]


def _judge(row: dict, test: dict, seen: Unseen | None, spent: tuple | None,
           tries: luck.Tries) -> Judged:  # fmt: skip
    held = row["summary"][CHECK]
    shapes = [s and luck.Shape(*s) for s in held["shapes"]]
    chance = luck.chances(shapes, held["days"], tries)
    parts = replace(Parts(**held["parts"]), chance=chance.chance, unseen=spent)
    return Judged(row["params"]["of"], f"{row['at'].isoformat()}", parts, judge(parts), chance,
                  seen, test["start_day"], test["end_day"])  # fmt: skip


# The unseen days

ONCE = (
    "This can be looked at once. It runs this version on the days that no test of this strategy "
    "has used. After that they are known for good, also for every later version of this strategy"
)
OTHERS = (
    "Other strategies of yours have used some of these days already. If you wrote these rules with "
    "that in mind, the look proves less"
)


@capability(
    id="backtest.unseen", title="Look at the unseen days",
    does="Runs a tested strategy once on the days that were held back from every test, after your "
         "yes. A second look shows the same and proves nothing",
    items=("N-19", "X-AF-3"), writes=True, example={"strategy": "Above the 200-day average"},
    **ABOUT,
)  # fmt: skip
def unseen_days(ctx: Context, given: Which) -> Answer:
    test = again.chosen(ctx, given)

    def before() -> dict:
        with ctx.space() as conn:
            begin, end = unseen.held_back(conn, test.strategy_id)
            old = unseen.kept(conn, test.strategy_id, test.version_id, test.cash)
            seen = unseen.was_seen(conn, test.strategy_id, test.strategy)
            others = unseen.by_others(conn, test.strategy_id)
        return {"begin": begin, "end": end, "old": old and unseen.plain(old), "seen": seen,
                "others": others}  # fmt: skip

    plan = ctx.step("unseen days", before)
    if plan["old"]:
        again.shut(ctx)
        return page.look_answer(test, _read(plan["old"]))
    if not plan["seen"]:
        doubts = (ONCE, OTHERS) if plan["others"] else (ONCE,)
        ask_first(ctx, "this look", lambda _: ({d: d for d in doubts}, ""), ask="Look now?",
                  waits="Not looked yet", undone="the unseen days were not looked at")  # fmt: skip
    promised = _promised(ctx, test, date.fromisoformat(plan["begin"]),
                         date.fromisoformat(plan["end"]))  # fmt: skip
    prices = load(ctx, test.strategy, date.fromisoformat(plan["begin"]),
                  date.fromisoformat(plan["end"]))  # fmt: skip
    store.allowed(ctx, "derive")
    bill = Charges(ctx, test.strategy)
    ctx.progress("Running the rules on the unseen days")
    held = save(ctx, "look", lambda conn, _: plain(unseen.plain(unseen.look(
        ctx, conn, test.strategy_id, test.version_id, test.strategy, prices, bill, test.cash,
        promised=promised,
    ))))  # fmt: skip
    return page.look_answer(test, _read(held))


def _read(held: dict[str, Any]) -> Unseen:
    told = {k: v for k, v in held.items() if k != "as_promised"}
    told |= {k: date.fromisoformat(held[k]) for k in ("start", "end")}
    told |= {"promised": held["promised"] and tuple(held["promised"]),
             "left_out": tuple(held["left_out"])}  # fmt: skip
    return Unseen(**told)


def _promised(ctx: Context, test: Chosen, begin: date, end: date) -> tuple[float, float] | None:
    """From the daily changes that the test wrote down. None when its file is gone."""

    def work() -> dict:
        days = len(ctx.data.trading_days(begin, end, market=test.strategy.market))
        line = _changes(ctx, test.returns_file)
        return {"range": None if line is None else luck.expected(line, days - 1)}

    held = ctx.step("what to expect", work)["range"]
    return held and tuple(held)


def _changes(ctx: Context, file: str | None) -> np.ndarray | None:
    if not file:
        return None
    try:
        held = files.read(ctx.db, ctx.tenant_id, UUID(file))
    except files.NoFile:
        return None
    ctx.source(files.source(held.about))
    rows = csv.DictReader(io.StringIO(held.content.decode()))
    return np.array([float(r["change"]) for r in rows if r["change"]])
