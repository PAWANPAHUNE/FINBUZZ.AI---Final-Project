"""Reads everything that a test runs on, once, as it was known on the last day of the test.

A share whose prices cannot be trusted is left out by name and never repaired, and the gate of
`data.panel` says whether enough of the index is left. Shares are read in pieces, and of each
piece only numbers are kept: half a thousand shares over ten years are a million bars.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from itertools import pairwise
from math import ceil, log
from typing import Any

import numpy as np

from finbuzz.core.contracts import SourceRef
from finbuzz.data import panel, quality
from finbuzz.data.adjust import NEAR_DAYS
from finbuzz.data.contracts import BESIDE, Action, Bars, Data, DataGap, Listed, Rule
from finbuzz.finance.charges import Bill
from finbuzz.quant import costs, formula
from finbuzz.quant.engine import SHARES_CHANGE, Rules
from finbuzz.quant.fills import usable_from
from finbuzz.quant.prices import CORRECTED, Prices, Table, steps
from finbuzz.quant.spec import STOP_RANGE, Strategy, index_of, look_back
from finbuzz.services.kit import CannotDo, Context
from finbuzz.services.risk.rates import ASSUMED, price_step
from finbuzz.services.words import many

PIECE = 50
SPARE = 10
"""Trading days more than the rules look back, for days on which a share did not trade."""
DAYS_A_YEAR = 240
"""Fewer than any market we read has, so that enough days are asked for."""
MOST_ROUNDS = 3
NO_STEP = ("Prices of orders go to the next step of 0.05 on days for which the rule book does not "
           "know the price step. Nobody checked that.")  # fmt: skip
MOST_NOTES = 12
MOST_LATE = 5
PAID, BANDS = "settlement.equity_days", "circuit.share_bands"
NEVER_CHANGES = "list_never_changes"
TOLD_BY_PRICE = 1.2
"""From this factor on, a price that jumps by it and back within days shows a wrong split day. A
smaller bonus is not told from an ordinary week. Our own limit."""
QUOTED = 100
"""Real prices are to the paisa or the cent, and under 1 to four digits, as fills.DayBar has them.
A source gives 1499.949951171875 for 1499.95."""


def load(ctx: Context, strategy: Strategy, start: date, end: date) -> Prices:
    """Raises DataGap or CannotDo with a plain reason. Rights are checked by the caller, with
    `store.allowed`, because a test and a practice account need different ones."""
    _can_be_tested(strategy)
    back = look_back(strategy)
    wanted, roster = back + SPARE + back // 20, None
    for _ in range(MOST_ROUNDS):
        days, first, notes = _days(ctx, strategy.market, start, end, wanted)
        roster = roster or _roster(ctx, strategy, days[first:])
        got = _read(ctx, strategy.market, sorted(frozenset().union(*roster.values())), days, end)
        if not _is_older(ctx, strategy.market, got, days, first, back):
            break
        wanted *= 2
    if not got.cells:
        raise CannotDo(f"no share is left to test: {_first_reason(got.left_out)}", "no_prices",
                       "missing")  # fmt: skip
    index, more = _index(ctx, strategy, days, first, end)
    return _made(ctx, strategy, days, first, roster, got, index, (*notes, *got.notes, *more))


def _can_be_tested(strategy: Strategy) -> None:
    if strategy.segment == "future":
        raise CannotDo(
            "futures cannot be tested yet: it needs the prices of every single contract, and the "
            "prices of the share itself would leave out the rolling and the margin. Test the same "
            "rules with segment: delivery", "no_contract_prices", "missing",
        )  # fmt: skip
    if strategy.market == "US" and strategy.universe.index:
        raise CannotDo(
            f"which shares were in {strategy.universe.index} on a past day is not known from any "
            "free source here, and today's list would hide those that failed. Name the shares "
            "under symbols instead", "no_members", "missing",
        )  # fmt: skip


def _first_reason(left_out: Mapping[str, str]) -> str:
    return next((f"{s}: {why}" for s, why in left_out.items()), "nothing was found")


def _noted_once(ctx: Context, what: str, read: Callable[[Data], Any]) -> Any:
    """Hundreds of answers of the same few sources become one source each, with the same rights.
    Otherwise the page of a result would name every share three times."""
    other = Context(ctx.run, ctx.data._data, ctx.prefix)
    found = read(other.data)
    alike: dict[tuple, list[SourceRef]] = {}
    for ref in other.sources.values():
        helped = ref.dataset[ref.dataset.find(" (with ") :] if " (with " in ref.dataset else ""
        alike.setdefault((ref.provider, ref.licence_id, ref.rights, helped), []).append(ref)
    for (*_, helped), refs in alike.items():
        seal = hashlib.sha256("".join(sorted(r.hash for r in refs)).encode()).hexdigest()
        ctx.source(refs[0].model_copy(update={
            "dataset": f"{what}{helped}", "hash": seal,
            "retrieved_at": min(r.retrieved_at for r in refs),
        }))  # fmt: skip
    return found


def _once(ctx: Context, name: str, read: Callable[[], _Got]) -> _Got:
    """Read inside a step, so that the rights are saved with it. The prices themselves do not go
    into the record, they would be megabytes: a run that goes on reads them again, and stops when
    they are not the same."""
    fresh: list[_Got] = []

    def look() -> dict:
        fresh.append(read())
        return {"same": fresh[0].digest()}

    saved = ctx.step(name, look)
    made = fresh[0] if fresh else read()
    if made.digest() != saved["same"]:
        raise CannotDo("the prices were changed by their source while this test was stopped. "
                       "Start it again", "data_changed")  # fmt: skip
    return made


# Days


def _days(
    ctx: Context, market: str, start: date, end: date, back: int
) -> tuple[list[date], int, list[str]]:
    """The trading days, the row of the first one of the test, and what is not sure about them."""
    begin = start - timedelta(ceil(back * 365 / DAYS_A_YEAR) + SPARE)

    def look() -> dict:
        found = ctx.data.trading_days(begin, end, market=market)
        return {"days": list(found), "notes": list(getattr(found, "notes", ()))}

    held = ctx.step("trading days", look)
    days = [date.fromisoformat(d) for d in held["days"]]
    before = sum(d < start for d in days)
    if before == len(days):
        raise CannotDo("there is no trading day in that time")
    first = min(before, back)
    return days[before - first :], first, held["notes"]


# Members


def _roster(ctx: Context, strategy: Strategy, days: list[date]) -> dict[date, frozenset[str]]:
    """The members from each day on, until the next day that is named."""
    held = strategy.universe
    if not held.index:
        return {days[0]: frozenset(held.symbols)}
    ctx.progress(f"Reading who was in {held.index} on each day")

    def look() -> dict:
        found = _noted_once(ctx, f"members of {held.index}", lambda data: _changes(
            lambda day: data.members(held.index, day), days))  # fmt: skip
        return {f"{day}": sorted(names) for day, names in found.items()}

    saved = ctx.step("members", look)
    return {date.fromisoformat(d): frozenset(names) for d, names in saved.items()}


def _changes(ask: Callable, days: Sequence[date]) -> dict[date, frozenset[str]]:
    """Asked for the first day of each month. Where two lists differ, the day of the change is
    looked for by halving, so a new member never counts before its day."""
    known: dict[int, frozenset[str]] = {}

    def at(n: int) -> frozenset[str]:
        if n not in known:
            known[n] = frozenset(i.symbol for i in ask(days[n]))
        return known[n]

    found = {days[0]: at(0)}
    marks = [n for n in range(1, len(days)) if days[n].month != days[n - 1].month]
    todo = list(pairwise(dict.fromkeys([0, *marks, len(days) - 1])))[::-1]
    while todo:
        a, b = todo.pop()
        if at(a) == at(b):
            continue
        if b - a == 1:
            found[days[b]] = at(b)
        else:
            middle = (a + b) // 2
            todo += [(middle, b), (a, middle)]
    return found


# Prices


@dataclass
class _Got:
    cells: dict[str, np.ndarray] = field(default_factory=dict)
    """For each share a row for each day: the five corrected figures and the real close."""
    actions: dict[str, list[Action]] = field(default_factory=dict)
    left_out: dict[str, str] = field(default_factory=dict)
    called: dict[str, str] = field(default_factory=dict)
    """The name of today for each name that was asked for. An index has had shares under both."""
    notes: list[str] = field(default_factory=list)

    def digest(self) -> str:
        made = hashlib.sha256()
        for symbol, cells in sorted(self.cells.items()):
            made.update(symbol.encode())
            made.update(cells.tobytes())
        acts = {s: [(a.kind, f"{a.ex_day}", a.value) for a in held]
                for s, held in self.actions.items()}  # fmt: skip
        made.update(json.dumps([acts, self.left_out, self.called], sort_keys=True).encode())
        return made.hexdigest()

    def add(self, more: _Got) -> None:
        for name in ("cells", "actions", "left_out", "called"):
            getattr(self, name).update(getattr(more, name))
        self.notes += more.notes


def _read(ctx: Context, market: str, names: list[str], days: list[date], end: date) -> _Got:
    got = _Got()
    for n in range(0, len(names), PIECE):
        part = names[n : n + PIECE]
        ctx.progress(f"Reading the prices of {n + len(part)} of {len(names)} shares")
        what = f"prices, splits and dividends of {many(len(part), 'share')}"

        def read(part: list[str] = part, what: str = what) -> _Got:
            return _noted_once(ctx, what, lambda data: _piece(data, market, part, days, end))

        got.add(_once(ctx, "prices", read))
    got.notes = list(dict.fromkeys(got.notes))
    return got


def _piece(data: Data, market: str, names: list[str], days: list[date], end: date) -> _Got:
    got, rows = _Got(), {d: n for n, d in enumerate(days)}
    found, gaps = data.many_bars(names, days[0], end, market=market, known_on=end)
    got.left_out |= {name: gap.reason.rstrip(".") for name, gap in gaps.items()}
    corrected: dict[str, np.ndarray] = {}
    for name, bars in found.items():
        if why := _not_usable(bars):
            got.left_out[name] = why
            continue
        got.called[name] = bars.symbol
        corrected[bars.symbol] = _cells(bars, rows)[:, 3]
    del found
    real, gaps = data.many_bars(
        sorted(got.called), days[0], end, market=market, adjusted=False, known_on=end
    )
    for name, bars in real.items():
        symbol = bars.symbol
        if symbol in got.cells or symbol not in corrected:
            continue
        cells, by = _together(_cells(bars, rows), corrected.pop(symbol))
        if not np.isfinite(by).any():
            got.left_out[name] = "it has no price on any trading day of that time"
            continue
        try:
            held = data.actions(symbol, market=market, known_on=end)
        except DataGap as gap:
            got.left_out[name] = gap.reason.rstrip(".")
            continue
        if why := _on_a_wrong_day(days, cells, by):
            got.left_out[name] = why
            continue
        got.cells[symbol] = cells
        got.actions[symbol] = _on_their_days(held, days, cells, by, bars)
        for action in got.actions[symbol]:
            if action.kind in BESIDE:
                cells[[d < action.ex_day for d in days], 4] /= action.value
        got.notes += held.notes_after(days[0]) if isinstance(held, Listed) else ()
    for name in sorted(got.called):
        if got.called[name] not in got.cells:
            del got.called[name]
            got.left_out.setdefault(name, "there are no real prices of it, only corrected ones")
    return got


def _not_usable(bars: Bars) -> str:
    """Why no rule may be worked out on these prices. Empty: they are fine."""
    if not bars.adjusted:
        return (bars.notes[-1] if bars.notes else "its splits are not known").rstrip(".")
    faults = [*quality.impossible(bars.rows), *quality.doubled(bars.rows),
              *(f for f in quality.jumps(bars.rows) if f.kind == "split")]  # fmt: skip
    if faults:
        return f"its prices are wrong on {faults[0].day:%d %b %Y}: {faults[0].text}"
    if not any(r.volume for r in bars.rows):
        return ("nobody trades it: an index or a fund value cannot be bought. Test a fund that "
                "follows it, such as NIFTYBEES")  # fmt: skip
    return ""


def _cells(bars: Bars, rows: Mapping[date, int]) -> np.ndarray:
    made = np.full((len(rows), len(CORRECTED)), np.nan)
    for r in bars.rows:
        if (n := rows.get(r.day)) is not None:
            made[n] = (r.open, r.high, r.low, r.close, r.volume)
    return made


def _together(real: np.ndarray, corrected: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The real prices as they were quoted, corrected again by the same factors, and those. The
    volume too: what of it was no change of the number of shares comes off later."""
    by = real[:, 3] / corrected
    quoted = _quoted(real[:, :4])
    # A source may round a close to just outside the range of its day, and quality lets it pass.
    ends = quoted[:, [0, 3]]
    quoted[:, 1] = np.maximum(quoted[:, 1], ends.max(axis=1))
    quoted[:, 2] = np.minimum(quoted[:, 2], ends.min(axis=1))
    cells = np.column_stack([quoted / by[:, None], real[:, 4] * by, quoted[:, 3]])
    cells[~np.isfinite(by)] = np.nan
    return cells, by


def _quoted(prices: np.ndarray) -> np.ndarray:
    def to(parts: int) -> np.ndarray:
        # A half goes up, as in finance.money. Rounded first: 1.005 x 100 is a little less.
        return np.floor(np.round(prices * parts, 6) + 0.5) / parts

    small = to(QUOTED**2)
    return np.where(small >= 1, to(QUOTED), small)


def _on_a_wrong_day(days: list[date], cells: np.ndarray, by: np.ndarray) -> str:
    """Why a split cannot stand on its day: the corrected price jumps by just this factor there,
    and by the same factor back a few days before or after. For those days the account would show
    money that nobody has. Empty: all is well. `quality.jumps` finds this from 2 for 1 on."""
    traded = np.flatnonzero(np.isfinite(cells[:, 3]))
    known, moves = [days[n] for n in traded], cells[traded[1:], 3] / cells[traded[:-1], 3]
    for day, factor in steps(known, by[traded]).items():
        if max(factor, 1 / factor) < TOLD_BY_PRICE - 1e-6:
            continue
        near = [n for n, d in enumerate(known[1:]) if abs((d - day).days) <= NEAR_DAYS]
        there = known.index(day) - 1
        if _nearly(moves[there], factor) and any(_nearly(moves[n], 1 / factor) for n in near):
            return (f"a split or bonus of {factor:g} shares for one is dated {day:%d %b %Y}, and "
                    "its price looks as if that was another day")  # fmt: skip
    return ""


def _nearly(move: float, factor: float) -> bool:
    """Closer to the factor than to no move at all."""
    return abs(log(move) / log(factor) - 1) < 0.5


def _on_their_days(
    held: Iterable[Action], days: list[date], cells: np.ndarray, by: np.ndarray, bars: Bars
) -> list[Action]:
    """Sources differ by some days about a split. It counts on the day on which these prices
    show it: a day too early would double the account for a day."""
    traded = np.flatnonzero(np.isfinite(cells[:, 3]))
    held = list(held)
    changes = [a for a in held if a.kind in (*SHARES_CHANGE, *BESIDE)]
    made = [a for a in held if a not in changes and a.ex_day >= days[0]]
    for day, factor in steps([days[n] for n in traded], by[traded]).items():
        near = min(changes, key=lambda a: abs((a.ex_day - day).days), default=None)
        about = {"kind": "split", "source": bars.source}
        if near and abs((near.ex_day - day).days) <= NEAR_DAYS:
            about = {"kind": near.kind, "source": near.source, "note": near.note}
        made.append(Action(ex_day=day, value=factor, **about))
    # No price shows a split after the last one, but the old prices are corrected for it.
    made += [a for a in changes if a.ex_day > days[traded[-1]]]
    return sorted(made, key=lambda a: a.ex_day)


def _is_older(
    ctx: Context, market: str, got: _Got, days: list[date], first: int, back: int
) -> bool:
    """Whether a share has too few days before the test here, but older ones at the source. A
    share that was listed later has none, and gives no signal until it has enough."""
    short = sorted(s for s, cells in got.cells.items()
                   if np.isfinite(cells[:first, 3]).sum() < min(back, first))  # fmt: skip

    def look() -> dict:
        until = days[0] - timedelta(1)
        found, _ = ctx.data.many_bars(
            short, until - timedelta(365), until, market=market, known_on=days[-1]
        )
        return {"found": sorted(found)}

    return bool(short) and bool(ctx.step("older prices", look)["found"])


def _index(
    ctx: Context, strategy: Strategy, days: list[date], first: int, end: date
) -> tuple[np.ndarray, list[str]]:
    name, closes = index_of(strategy), np.full(len(days), np.nan)

    def look() -> dict:
        found, gaps = ctx.data.many_bars([name], days[0], end, market=strategy.market, known_on=end)
        rows = [[r.day, r.close] for r in found[name].rows] if name in found else []
        return {"rows": rows, "why": gaps[name].reason if name in gaps else ""}

    held = ctx.step("index", look)
    texts = (*strategy.rules().values(), *strategy.signals.values())
    if not held["rows"]:
        if any("above_index(" in text for text in texts):
            raise CannotDo(f"a rule compares with {name}, and {held['why']}", "no_index", "missing")
        if rules := strategy.market_rules():
            raise CannotDo(f"{' and '.join(rules)} reads the {name}, and {held['why']}. Name "
                           "another index under market_index", "no_index", "missing")  # fmt: skip
        return closes, [f"Nothing is compared with {name}: {held['why'].rstrip('.')}."]
    rows = {d.isoformat(): n for n, d in enumerate(days)}
    for day, close in held["rows"]:
        if day in rows:
            closes[rows[day]] = close
    lost = int(np.isnan(closes[first:]).sum())
    if lost and strategy.market_rules():
        return closes, [f"{name} has no close on {many(lost, 'day')} of the test. On such a day a "
                        "rule on the index alone counts as not true."]  # fmt: skip
    return closes, []


# Putting it together


def _made(
    ctx: Context, strategy: Strategy, days: list[date], first: int,
    roster: Mapping[date, frozenset[str]], got: _Got, index: np.ndarray, notes: Iterable[str],
) -> Prices:  # fmt: skip
    called = {day: frozenset(got.called.get(s, s) for s in names) for day, names in roster.items()}
    called = _until_they_ended(called, got.actions)
    symbols = sorted(got.cells)
    members = np.zeros((len(days), len(symbols)), dtype=bool)
    begins = sorted(called)
    for n, day in enumerate(begins):
        until = begins[n + 1] if n + 1 < len(begins) else date.max
        inside = [k for k, d in enumerate(days) if day <= d < until]
        members[np.ix_(inside, [k for k, s in enumerate(symbols) if s in called[day]])] = True
    stacked = np.stack([got.cells[s] for s in symbols], axis=1)
    arrays = {name: np.ascontiguousarray(stacked[:, :, n]) for n, name in enumerate(CORRECTED)}
    said = [*_too_early(strategy, days, first, symbols, arrays["close"], members),
            *dict.fromkeys(notes)]  # fmt: skip
    if len(said) > MOST_NOTES:
        said = [*said[:MOST_NOTES], f"{len(said) - MOST_NOTES} more notes about the data."]
    return Prices(
        days=tuple(days), symbols=tuple(symbols), **arrays,
        price=np.ascontiguousarray(stacked[:, :, -1]), members=members, actions=got.actions,
        panel=_gate(strategy, days, first, called, got),
        left_out=dict(sorted(got.left_out.items())), index_close=index,
        rules=_rules(ctx, strategy.market, days), first=first, roster=called, notes=tuple(said),
    )  # fmt: skip


def _until_they_ended(
    roster: Mapping[date, frozenset[str]], actions: Mapping[str, list[Action]]
) -> dict[date, frozenset[str]]:
    """Nobody can buy a share after its last day, so no price of it is missing then."""
    ended = {s: a.ex_day for s, held in actions.items() for a in held if a.kind == "end"}
    made, now = {}, frozenset()
    for day in sorted({*roster, *(d for d in ended.values() if d > min(roster))}):
        now = roster.get(day, now)
        made[day] = frozenset(s for s in now if s not in ended or day < ended[s])
    return made


def _too_early(
    strategy: Strategy, days: list[date], first: int, symbols: list[str], close: np.ndarray,
    members: np.ndarray,
) -> list[str]:  # fmt: skip
    """Whether the rule to buy lacked older prices on the first days of the test, and which of the
    shares that a person named had them only later."""
    texts = [strategy.enter, *([STOP_RANGE] if strategy.exit.ranges else [])]
    back = max(formula.needs(t, strategy.params, strategy.signals) for t in texts)
    enough = np.cumsum(np.isfinite(close), axis=0) > back
    ready = (enough & members)[first:]
    if not ready.any():
        return [f"The rule to buy looks back on {many(back, 'trading day')}, and no share has so "
                "many on any day of the test."]  # fmt: skip
    said = []
    if idle := int(ready.any(axis=1).argmax()):
        said.append(f"The rule to buy looks back on {many(back, 'trading day')}. No share had so "
                    f"many on the first {many(idle, 'day')} of the test.")  # fmt: skip
    if strategy.universe.symbols:
        since = {s: int(ready[:, k].argmax()) if ready[:, k].any() else None
                 for k, s in enumerate(symbols)}  # fmt: skip
        late = [f"{s} from {days[first + n]:%d %b %Y} on" if n is not None else f"{s} never"
                for s, n in since.items() if n is None or n > idle]  # fmt: skip
        if late:
            more = f" and {len(late) - MOST_LATE} more" if len(late) > MOST_LATE else ""
            said.append("Some shares had enough older prices for the rule to buy only later: "
                        f"{', '.join(late[:MOST_LATE])}{more}.")  # fmt: skip
    return said


def _gate(
    strategy: Strategy, days: list[date], first: int, roster: Mapping[date, frozenset[str]],
    got: _Got,
) -> panel.Panel:  # fmt: skip
    """`data.panel` on the shares that are really in the test, so one that was left out counts as
    missing. A list that a person chose never changes, and there a share counts from its first
    price on: it was not in the list of an index before."""
    table = Table(days, {s: cells[:, :-1] for s, cells in got.cells.items()})
    if strategy.universe.index:
        return panel.check(days[first:], roster, table)
    since = {s: next(iter(rows)).day for s, rows in table.items()}
    begins = sorted({max(day, days[first]) for day in since.values()} | {days[first]})
    listed = {d: frozenset(s for s, day in since.items() if day <= d) for d in begins}
    made = panel.check(days[first:], _until_they_ended(listed, got.actions), table)
    kept = [f for f in made.findings if f.code not in (NEVER_CHANGES, "no_members")]
    status = "INSUFFICIENT_DATA" if any(f.blocks for f in kept) else "WARN" if kept else "PASS"
    return made._replace(findings=kept, status=status)


# Rules and charges


def _rules(ctx: Context, market: str, days: list[date]) -> Rules:
    notes: dict[str, None] = {}
    rows = {d: n for n, d in enumerate(days)}

    def step(price: Decimal, day: date) -> Decimal:
        made, said = price_step(ctx, market, "delivery", price, None, on=day)
        notes.update(dict.fromkeys(NO_STEP if s.startswith(ASSUMED) else s for s in said))
        return made

    def paid_on(day: date) -> date:
        settle = int(_dated(ctx, PAID, day, notes).value) if market == "IN" else 1
        n = rows[day]
        later = days[n : n + settle + 1]
        return usable_from(day, later, settle) if len(later) > settle else date.max

    bands: tuple[float, ...] = ()
    if market == "IN":
        bands = tuple(float(b) for b in _dated(ctx, BANDS, days[-1], notes).value)
    else:
        notes["The money of a sale is counted as there on the next trading day. Before 28 May 2024 "
              "it took one day longer in the United States."] = None  # fmt: skip
    return Rules(bands=bands, step=step, paid_on=paid_on, notes=notes)


def _dated(ctx: Context, name: str, day: date, notes: dict[str, None]) -> Rule:
    """The rule of that day, or of the first day there is one, and then a note says so."""
    try:
        return ctx.data.rule(name, day)
    except DataGap as gap:
        if gap.reason_code != costs.NO_RULE:
            raise
    rule = ctx.data.rule(name)
    if name == PAID:
        since = f"{rule.start:%d %b %Y}"
        notes[f"The money of a sale is counted as there after {rule.value:g} trading day. The "
              f"rule book knows that from {since} on; before, it took longer."] = None  # fmt: skip
    return rule


class Charges:
    """The charges of each order by the rules of its day. `notes` says what is not sure."""

    def __init__(self, ctx: Context, strategy: Strategy) -> None:
        self._ctx, self._strategy = ctx, strategy
        self.notes: dict[str, None] = {}

    def __call__(self, side: str, price: Decimal, quantity: int, day: date) -> Bill:
        held = self._strategy
        made, said = costs.bill(self._ctx, held.costs, held.market, held.segment, side, price,
                                quantity, day)  # fmt: skip
        self.notes.update(dict.fromkeys(said))
        return made
