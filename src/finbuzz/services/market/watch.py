"""Drift watch: did a source, a model, a measure or a kind of trade change its behaviour?"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Iterable, Sequence
from datetime import date, timedelta
from typing import NamedTuple

from pydantic import Field

from finbuzz.data.contracts import Bar, DataGap
from finbuzz.finance import watch
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Table, capability
from finbuzz.services.market import coach
from finbuzz.services.market.coach import Daily
from finbuzz.services.market.common import (
    last_session,
    say_day,
    title,
)
from finbuzz.services.market.looks import Missing, gaps
from finbuzz.services.news.common import followed
from finbuzz.services.theses import store
from finbuzz.services.theses.store import Symbol

BACK = 60
LAG = 3
"""Trading days a source may be behind the newest one."""
FEWEST_CALLS = 3
RARE = 0.01
SCORE_ROOM = 25.0
MOST_COMPARED = 20


class Look(NamedTuple):
    kind: str
    what: str
    usual: float
    room: float
    now: float
    unit: str

    @property
    def is_odd(self) -> bool:
        return abs(self.now - self.usual) > self.room


class WatchInput(Daily):
    symbols: list[Symbol] = Field(
        [], max_length=20,
        description="Shares or indices whose prices are compared between the sources. Left empty: "
        "the Nifty 50 and the shares of your trade ideas that are waiting or open",
    )  # fmt: skip


@capability(
    id="market.drift_watch", service="Data & Rulebook", title="Drift watch",
    does="Notices when a price source, an AI model, a market score or one of your kinds of trade "
         "suddenly behaves differently than before",
    example={"symbols": ["NIFTY50"]}, private=True, slow=True,
)  # fmt: skip
def drift_watch(ctx: Context, given: WatchInput) -> Answer:
    day = last_session(ctx, given.on)
    looks: list[Look] = []
    missing: list[Missing] = []
    symbols = given.symbols or _usual_names(ctx)
    for symbol in symbols:
        ctx.progress(f"Comparing the sources of {symbol}")
        try:
            looks += _sources(ctx, symbol, day, missing)
        except DataGap as gap:
            missing.append(Missing.of(title(symbol), gap))
    ctx.progress("Looking at models, scores and trades")
    looks += _models(ctx, day)
    looks += _scores(ctx, day)
    trades = _trades(ctx, day)
    if not looks and not trades:
        raise CannotDo(
            f"nothing has {watch.FEWEST} earlier days to compare with yet", "too_little_past",
            "not_evaluable",
        )  # fmt: skip
    odd = [x for x in looks if x.is_odd]
    rare = [t for t in trades if t[4] < RARE]
    silent = [m for m in missing if m.last_day]
    count = len(odd) + len(rare) + len(silent)
    return Answer(
        headline=f"{count} things behave differently than before on {say_day(day)}."
        if count else f"Nothing behaves differently than before on {say_day(day)}.",
        facts=[Fact(label="Found", value=count), Fact(label="Looked at", value=len(looks))],
        tables=[
            Table(title="Different than before",
                  columns=["Kind", "What", "Usual", "Room around it", "Now", "In"],
                  rows=[_row(x) for x in odd]),
            Table(title="Fewer winners than before",
                  columns=["Kind of trade", "Winners before", "Winners lately", "Trades lately",
                           "Chance if nothing changed"],
                  units=["", "%", "%", "", "%"],
                  rows=[[n, a, b, c, round(100 * p, 2)] for n, a, b, c, p in rare]),
            gaps(missing),
            Table(title="All that was looked at",
                  columns=["Kind", "What", "Usual", "Room around it", "Now", "In"],
                  rows=[_row(x) for x in looks]),
        ],
        notes=[f"Prices compared for: {', '.join(title(s) for s in symbols)}.",
               "Usual is the middle of the days before. A value is called different when it lies "
               "more than five usual distances away, and at least as far as the least room.",
               f"Something with fewer than {watch.FEWEST} earlier days is not judged.",
               "A difference is a reason to look, not a proof of a fault.",
               *(["This ran after its time."] if given.late else [])],
        status="partial" if missing else "ok", reason_code="part_missing" if missing else "",
        as_of=day,
        data={"day": day, "count": count, "odd": [x._asdict() for x in odd],
              "silent": [m._asdict() for m in silent], "trades": [t[0] for t in rare]},
    )  # fmt: skip


def _usual_names(ctx: Context) -> list[str]:
    """What is compared when nothing is named: the index, then the shares of live ideas."""
    try:
        yours, _ = followed(ctx, [])
    except CannotDo:
        yours = []
    return list(dict.fromkeys(["NIFTY50", *yours]))[:MOST_COMPARED]


def _row(x: Look) -> list:
    return [x.kind, x.what, round(x.usual, 3), round(x.room, 3), round(x.now, 3), x.unit]


def _look(kind: str, what: str, values: Sequence[float], least: float, unit: str) -> Iterable[Look]:
    held = watch.usual(values[:-1], least) if values else None
    if held:
        yield Look(kind, what, held.middle, held.room, values[-1], unit)


def _sources(ctx: Context, symbol: str, day: date, missing: list[Missing]) -> list[Look]:
    """Between two sources, and each against its own past."""
    found, _ = ctx.data.by_source(symbol, day - timedelta(BACK), day)
    rows = {n: {r.day: r for r in b.rows if r.day <= day} for n, b in found.items()}
    rows = {n: r for n, r in rows.items() if r}
    if not rows:
        raise DataGap("no_prices", f"no source has prices of {title(symbol)}")
    every = sorted({d for r in rows.values() for d in r})
    # A bonus or split changes price and volume of that day for a good reason.
    split = {a.ex_day for a in ctx.data.actions(symbol)}
    looks: list[Look] = []
    for name, held in rows.items():
        behind = sum(d > max(held) for d in every)
        if behind > LAG:
            missing.append(Missing(f"{title(symbol)} from {name}", "others have newer days",
                                   max(held)))  # fmt: skip
            continue
        looks += _alone(name, symbol, held, split)
    names = list(rows)
    for i, one in enumerate(names):
        for two in names[i + 1 :]:
            both = [d for d in every if d in rows[one] and d in rows[two]]
            apart = [100 * (rows[two][d].close / rows[one][d].close - 1) for d in both]
            looks += _look("source", f"{title(symbol)}: {two} against {one}", apart, 0.5, "%")
    return looks


def _alone(name: str, symbol: str, held: dict[date, Bar], split: set[date]) -> list[Look]:
    days = sorted(held)
    moves = [100 * (held[b].close / held[a].close - 1)
             for a, b in zip(days, days[1:], strict=False) if b not in split]  # fmt: skip
    size = [math.log10(held[d].volume) for d in days if held[d].volume > 0]
    looks = list(_look("source", f"{title(symbol)}: size of its volume from {name}", size, 1.0,
                       "powers of ten"))  # fmt: skip
    if days[-1] not in split:
        looks += _look("source", f"{title(symbol)}: move of a day from {name}", moves, 20, "%")
    return looks


def _models(ctx: Context, day: date) -> list[Look]:
    """Length, speed and failures of the answers of each model, day by day."""
    with ctx.space() as conn:
        rows = conn.execute(
            "SELECT name, (at AT TIME ZONE 'Asia/Kolkata')::date AS day, "
            "count(*) FILTER (WHERE kind = 'model') AS calls, count(*) AS tries, "
            "avg(output_tokens) FILTER (WHERE kind = 'model') AS tokens, "
            "avg(ms) FILTER (WHERE kind = 'model') AS ms FROM run_steps "
            "WHERE kind IN ('model', 'failure') AND (at AT TIME ZONE 'Asia/Kolkata')::date "
            "BETWEEN %s AND %s GROUP BY 1, 2 HAVING count(*) >= %s ORDER BY 1, 2",
            (day - timedelta(BACK), day, FEWEST_CALLS),
        ).fetchall()
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        groups[r["name"]].append(r)
    looks: list[Look] = []
    for name, held in groups.items():
        if held[-1]["day"] != day:
            continue
        failed = [1 - r["calls"] / r["tries"] for r in held]
        looks += _look("model", f"{name}: part of requests that failed", failed, 0.3, "of 1")
        for key, what, unit in (("tokens", "length of an answer", "tokens"),
                                ("ms", "time for an answer", "ms")):  # fmt: skip
            values = [float(r[key]) for r in held if r[key] is not None]
            if held[-1][key] is None or not values:
                continue
            middle = sorted(values)[len(values) // 2]
            looks += _look("model", f"{name}: {what}", values, middle, unit)
    return looks


def _scores(ctx: Context, day: date) -> list[Look]:
    """How far each score of the daily regime moved since the reading before."""
    with ctx.space() as conn:
        rows = conn.execute(
            "SELECT DISTINCT ON (day) result->'payload'->'data'->>'day' AS day, "
            "result->'sources' AS sources, "
            "result->'payload'->'data'->'scores' AS scores FROM runs WHERE ref = %s "
            "AND status = 'done' AND result->'payload'->'data'->>'day' BETWEEN %s AND %s "
            "ORDER BY day, finished_at DESC",
            (coach.ID, str(day - timedelta(BACK)), str(day)),
        ).fetchall()
    if not rows or rows[-1]["day"] != str(day):
        return []
    for r in rows:
        ctx.take_over(r["sources"] or [], [])
    looks: list[Look] = []
    for part in coach.PARTS:
        values = [r["scores"].get(part.key) for r in rows]
        if values[-1] is None:
            continue
        known = [v for v in values if v is not None]
        moves = [b - a for a, b in zip(known, known[1:], strict=False)]
        looks += _look("score", f"{part.name}: change in a day", moves, SCORE_ROOM, "points")
    return looks


def _trades(ctx: Context, day: date) -> list[tuple[str, float, float, int, float]]:
    """For each kind of trade: winners before and among the last ten."""
    with ctx.space() as conn:
        rows = store.results(conn, "IN", day - timedelta(730), day)
    kinds: dict[str, list[bool]] = defaultdict(list)
    for r in rows:
        kinds[r["sort"]].append(r["realised"] > 0)
    found = []
    for kind, won in kinds.items():
        before, lately = won[:-10], won[-10:]
        chance = watch.fewer_wins(before, lately)
        if chance is not None:
            rates = (round(100 * sum(w) / len(w), 1) for w in (before, lately))
            found.append((kind, *rates, len(lately), chance))
    if found:
        ctx.own("your trade ideas")
    return found
