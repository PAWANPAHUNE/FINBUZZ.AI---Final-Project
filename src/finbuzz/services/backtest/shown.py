"""How the result of a test is shown. Code writes every word of it: most prices may not be sent to
a model, so the answer must be complete without one. It says what rules did and advises nothing.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from finbuzz.quant import costs, measures, say
from finbuzz.quant.engine import Tested, rule_of
from finbuzz.quant.prices import Prices
from finbuzz.quant.spec import Strategy, index_of
from finbuzz.quant.universe import Charges
from finbuzz.services.kit import Answer, Chart, Context, Fact, Table
from finbuzz.services.risk.common import MONEY
from finbuzz.services.words import many, show

SERVICE = "Backtesting & Robustness Lab"
PAST = "Past results of rules, not a forecast. Nobody traded this."
MOST_ROWS = 300
MOST_NAMES = 20
WHY = {
    "market": "the rule on the index alone allowed no purchase",
    "no_place": "every place was taken",
    "too_dear": "one share is more than the size of a purchase allows",
    "no_money": "the money did not reach",
    "no_stop": "no stop could be worked out",
    "no_move": "the volatility of the share was not known",
    "locked_upper": "locked at the upper price limit, nobody sold",
    "locked_lower": "locked at the lower price limit, nobody bought",
    "thin": "too few shares were traded that day",
    "no_bar": "the share did not trade that day",
    "limit_not_reached": "the price was not reached",
    "stop_not_reached": "the price was not reached",
    "not_held": "the shares were not there any more",
    "split": "the share was split on that day, or gave a part of its value away",
    "ended": "the share was not traded any more",
}
RULE = {
    "enter": "the rule to buy", "when": "the rule to sell",
    "when_market": "the rule to sell by the index", "after_days": "the number of days",
    "stop": "the stop", "target": "the target", "ended": "the share is not traded any more",
}  # fmt: skip
OF_TRADES = "after charges, without dividends"
FILES = {
    "returns": "The account on each day and its change", "trades": "Every finished trade",
    "orders": "Every order that was filled, with its charges",
}  # fmt: skip


def on(day: date) -> str:
    return f"{day:%d %b %Y}"


@dataclass(frozen=True)
class Test:
    __test__ = False  # Its name looks like a test to pytest.

    strategy: Strategy
    prices: Prices
    tested: Tested
    summary: dict
    back: dict
    """The days that are held back: first, last, and is_new when this test fixed them. The days on
    the other side of them that were not tested, and whether the test comes after them."""
    saved: dict
    bill: Charges
    notes: list[str]

    @property
    def money(self) -> str:
        return MONEY[self.strategy.market]

    @property
    def index(self) -> str:
        return index_of(self.strategy)


def answer(ctx: Context, test: Test, kept: dict[str, str]) -> Answer:
    status, reason = _whole(test)
    return Answer(
        headline=_headline(test, status),
        facts=[*_facts(test), *_older(ctx, test)],
        tables=[t for t in (_rules(test), _trades(test), _held(test), _refused(test),
                            _left_out(test), _gate(test), _saved(kept)) if t.rows],
        charts=[_chart(test)],
        notes=list(dict.fromkeys(_notes(test, status))),
        files=list(kept.values()),
        data={"try_id": test.saved["try_id"], "version_id": test.saved["version_id"],
              "name": test.saved["name"], "version": test.saved["version"],
              "summary": test.summary, "files": kept,
              "held_back": [test.back["first"], test.back["last"]],
              "left_out": dict(test.prices.left_out), "panel": test.prices.panel.status},
        status=status, reason_code=reason, output_class="calculation",
        as_of=test.tested.days[-1], market=test.strategy.market,
    )  # fmt: skip


def _whole(test: Test) -> tuple[str, str]:
    """Whether every share that belonged to the test was in it."""
    gate = test.prices.panel
    if test.strategy.universe.index:
        return ("ok", "") if gate.status == "PASS" else ("partial", "survivorship")
    if test.prices.left_out or any(f.blocks for f in gate.findings):
        return "partial", "data_gaps"
    return "ok", ""


def _percent(part: float | None) -> float | None:
    return None if part is None else round(100 * part, 2)


def _headline(test: Test, status: str) -> str:
    held, money = test.summary, test.money
    made = f"{show(round(held['opening']), money)} became {show(round(held['final']), money)}"
    said = f"{made} from {on(test.tested.days[0])} to {on(test.tested.days[-1])}, after charges"
    if held["yearly"] is not None:
        said += f": {show(_percent(held['yearly']), '%')} a year"
    if held["index_change"] is not None:
        yearly = held["index_yearly"]
        change = held["index_change"] if yearly is None else yearly
        each = "" if yearly is None else " a year"
        said += (f". The {test.index} changed by {show(_percent(change), '%')}{each} in that "
                 "time, without dividends")  # fmt: skip
    if status != "ok":
        said += (". Some shares are missing in this test, see below" if test.prices.left_out else
                 ". The check of the data was not passed, see below")  # fmt: skip
    return f"{said}. {PAST}"


# Facts


def _facts(test: Test) -> list[Fact]:
    """A label and a `how` may go to a model although the prices may not, so neither holds a figure
    or a day of this test."""
    s, money = test.summary, test.money
    return [
        Fact(label="Account at the end", value=round(s["final"], 2), unit=money,
             how="cash and shares at the last close, after charges, before income tax"),
        Fact(label="Change", value=_percent(s["change"]), unit="%"),
        Fact(label="Change a year", value=_percent(s["yearly"]), unit="%",
             how="the steady yearly rate; not given for less than a year"),
        Fact(label="Index, change a year", value=_percent(s["index_yearly"]), unit="%",
             how="the index as a price, without its dividends"),
        Fact(label="Worst fall", value=_percent(s["worst_fall"]), unit="%",
             how="from a high of the account to the lowest day after it"),
        *_fall(s),
        Fact(label="Index, worst fall", value=_percent(s["index_worst_fall"]), unit="%"),
        Fact(label="Volatility a year", value=_percent(s["volatility"]), unit="%"),
        Fact(label="Sharpe ratio", value=_two(s["sharpe"]),
             how="yearly return for each unit of volatility, with a safe return of zero"),
        Fact(label="Sortino ratio", value=_two(s["sortino"]),
             how="the same, but only falls count as risk"),
        Fact(label="Finished trades", value=s["trades"], how="purchases that were sold again"),
        Fact(label="Trades that won", value=_percent(s["winning"]), unit="%", how=OF_TRADES),
        Fact(label="Average win", value=s["average_win"], unit=money, how=OF_TRADES),
        Fact(label="Average loss", value=s["average_loss"], unit=money, how=OF_TRADES),
        Fact(label="Charges paid", value=round(s["costs"], 2), unit=money,
             how="brokerage, taxes and fees; slippage is in the prices"),
        Fact(label="Turnover a year", value=_two(s["turnover"]), unit="x",
             how="half of all that was traded / the usual account, for one year"),
        Fact(label="Dividends", value=round(s["dividends"], 2), unit=money,
             how="and parts of a share that a split paid out"),
        Fact(label="Orders", value=s["orders"]),
        Fact(label="Orders refused", value=s["refused"],
             how="fully or in part; the table gives the reasons"),
        Fact(label="Chosen without an order", value=s["passed_over"],
             how="how often the rules chose a share that got no order; the table says why"),
        Fact(label="Saved as", value=f"{test.saved['name']}, version {test.saved['version']}"),
        Fact(label="Held back from", value=test.back["first"],
             how="no test of this strategy buys or sells on these days"),
        Fact(label="Held back to", value=test.back["last"]),
        Fact(label="Tests of this strategy so far", value=test.saved["of_family"],
             how="this one included; the more there are, the more luck is in the best one"),
    ]  # fmt: skip


def _fall(s: dict) -> list[Fact]:
    """The same labels with and without a fall: a missing one would tell a model about prices."""
    began, low, over = "no fall", "no fall", "no fall"
    if s["worst_fall"]:
        began, low = s["worst_fall_from"], s["worst_fall_low"]
        over = s["worst_fall_over"] or "not over yet"
    return [
        Fact(label="Worst fall began on", value=began, how="the day of that high"),
        Fact(label="Worst fall was deepest on", value=low),
        Fact(label="Worst fall was over on", value=over,
             how="the first day on which the account was back at that high"),
        Fact(label="Length of the worst fall", value=s["worst_fall_days"], unit="days",
             how="trading days from the high until it was over, or until the last day"),
    ]  # fmt: skip


def _two(value: float | None) -> float | None:
    return None if value is None else round(value, 2)


def _older(ctx: Context, test: Test) -> list[Fact]:
    """The rule book does not reach back for ever. What that means for this test, in money."""
    first = costs.first_ruled_day(ctx, test.strategy.market, test.strategy.segment)
    before = [f.bill.total for f in test.tested.fills if f.day < first]
    if not before:
        return []
    return [
        Fact(label="Oldest rates in the rule book", value=first,
             how="orders before that day are counted at the rates of that day"),
        Fact(label="Charges counted at these later rates",
             value=round(float(sum(before, Decimal(0))), 2), unit=test.money),
    ]  # fmt: skip


# Tables and chart


def _rules(test: Test) -> Table:
    return Table(title="The rules that were tested", columns=["In words"],
                 rows=[[line] for line in say.plainly(test.strategy)])  # fmt: skip


def _trades(test: Test) -> Table:
    held, left = test.tested.trades, _reasons(test.tested)
    title = "Trades"
    if len(held) > MOST_ROWS:
        title = f"Trades, the last {MOST_ROWS} of {len(held)}; all are in the file"
    return Table(
        title=title,
        columns=["Symbol", "Bought", "Price", "Sold", "Price sold", "Shares", "After charges",
                 "Sold because of"],
        units=["", "", test.money, "", test.money, "", test.money, ""],
        rows=[[t.symbol, t.opened.day, round(float(t.opened.price), 2), t.closed.day,
               round(float(t.closed.price), 2), round(float(t.quantity), 6),
               round(float(t.net), 2), left.get((t.symbol, t.closed.day), "part of a share")]
              for t in held[-MOST_ROWS:]],
    )  # fmt: skip


def _reasons(tested: Tested) -> dict[tuple[str, date], str]:
    return {(f.order.symbol, f.day): RULE[rule_of(f.order)]
            for f in tested.fills if f.order.side == "sell"}  # fmt: skip


def _held(test: Test) -> Table:
    return Table(
        title="Still held on the last day",
        columns=["Symbol", "Bought", "Price", "Shares", "Last close", "Close of", "Worth"],
        units=["", "", test.money, "", test.money, "", test.money],
        rows=[[p.symbol, p.opened, round(float(p.price), 2), p.quantity, float(p.last), p.seen,
               round(float(p.quantity * p.last), 2)] for p in test.tested.held],
    )  # fmt: skip


def _refused(test: Test) -> Table:
    """How many, and why. An order that was filled in part counts too."""
    counted: Counter[tuple[str, str, str]] = Counter()
    for passed in test.tested.passed:
        counted["chosen, but no order", "buy", passed.why] += 1
    for refused in test.tested.refused:
        order = refused.order
        counted[f"an order for {RULE[rule_of(order)]}", order.side, refused.why] += 1
    return Table(
        title="What was not filled, and why", columns=["What", "Side", "Why", "How often"],
        rows=[[what, side, WHY[why], n] for (what, side, why), n in counted.most_common()],
    )  # fmt: skip


def _left_out(test: Test) -> Table:
    return Table(
        title="Shares that are not in this test", columns=["Symbol", "Why"],
        rows=[[symbol, why] for symbol, why in test.prices.left_out.items()],
    )  # fmt: skip


def _gate(test: Test) -> Table:
    return Table(
        title="What the check of the data found", columns=["What", "Serious", "Examples"],
        rows=[[f.text, f.blocks, ", ".join(f.examples)] for f in test.prices.panel.findings],
    )  # fmt: skip


def _saved(kept: dict[str, str]) -> Table:
    return Table(title="Files", columns=["What", "Address"],
                 rows=[[FILES[name], f"/files/{id_}"] for name, id_ in kept.items()])  # fmt: skip


def _chart(test: Test) -> Chart:
    days, opening = test.tested.days, float(test.tested.opening)
    lines = {"This strategy": [round(float(v), 2) for v in test.tested.value]}
    if (index := measures.index_line(test.prices, days)) is not None:
        lines[f"The same money in the {test.index}"] = [
            round(opening * v / index.iloc[0], 2) for v in index
        ]
    return Chart(title="Value of the account", x=list(days), series=lines, unit=test.money)


# Notes


def _notes(test: Test, status: str) -> Iterator[str]:
    """What nobody must miss comes first, then what is special here, then how every test works."""
    s, prices, held = test.strategy, test.prices, test.tested
    yield PAST
    if status != "ok":
        yield _missing(test)
    yield from held.notes
    if s.universe.symbols:
        yield ("You chose these shares today, knowing how they did. Rules look better on shares "
               "that are known to have done well.")  # fmt: skip
    first, last = (on(date.fromisoformat(test.back[name])) for name in ("first", "last"))
    yield (f"The days from {first} to {last} were left out. No test of this strategy buys or sells "
           "on them, so that it can be checked once on days it never saw.")  # fmt: skip
    if test.back["is_after"]:
        yield ("This test begins after those days. Its first rules may look back on them, for "
               "averages and the like.")  # fmt: skip
    if test.back["not_tested"]:
        *ends, days = test.back["not_tested"]
        begin, end = (on(date.fromisoformat(day)) for day in ends)
        yield (f"Not tested either: {many(days, 'trading day')} from {begin} to {end}, on the "
               "other side of them. One test is one stretch of days, and the longer one was "
               "taken.")  # fmt: skip
    yield from test.notes
    yield from prices.notes
    yield ("Rules are read after the close and orders are filled on the next trading day. On one "
           "day only the highest and the lowest price are known, not which came first: when both "
           "the stop and the target were reached, the stop counts.")  # fmt: skip
    if s.size.risk_percent:
        yield ("The size of a purchase is planned by what its stop would cost. A price that jumps "
               "over the stop, or the price step of a cheap share, makes it more.")  # fmt: skip
    if s.exit.target_percent:
        yield ("A target counts as sold as soon as the price touched it. In a real market others "
               "may have been first.")  # fmt: skip
    if s.exit.stops or s.exit.target_percent:
        yield "A stop or a target counts from the day after the purchase, not on that day itself."
    if s.rebalance != "day":
        yield (f"Purchases are chosen once a {s.rebalance}. A place that becomes free stays empty "
               "until then.")  # fmt: skip
    if s.market == "IN":
        yield ("A share counts as locked at its price limit only when the whole day had one single "
               "price. A lock that opened again is not seen.")  # fmt: skip
    if _was_split(held):
        yield ("Where a share was split while it was held, the tables show its purchase in the "
               "shares and prices after the split.")  # fmt: skip
    if held.received:
        yield "Dividends count on the ex-day. In life they are paid some weeks later."
    yield "Income tax is not counted. The index is compared as a price, without its dividends."
    yield from test.bill.notes
    yield from prices.rules.notes


def _was_split(tested: Tested) -> bool:
    paid = {(f.order.symbol, f.day, f.price) for f in tested.fills if f.order.side == "buy"}
    shown = {(t.symbol, t.opened.day, t.opened.price) for t in tested.trades}
    return not paid >= shown | {(p.symbol, p.opened, p.price) for p in tested.held}


def _missing(test: Test) -> str:
    """Names the shares that should have been in the test, or what else is wrong with the data."""
    names = list(test.prices.left_out)
    listed = ", ".join(names[:MOST_NAMES])
    if len(names) > MOST_NAMES:
        listed += f" and {len(names) - MOST_NAMES} more"
    lacks = f"{many(len(names), 'share')} could not be tested: {listed}. " if names else ""
    found = test.prices.panel.findings
    if test.strategy.universe.index and any(f.blocks for f in found):
        return (f"Do not rely on this result: {lacks}The members of {test.index} and their prices "
                "do not fit together on all days. A test without the companies that failed looks "
                "too good.")  # fmt: skip
    if names:
        return f"This result is not complete. {lacks}".strip()
    return f"The check of the data found: {'; '.join(f.text for f in found)}. See the table."
