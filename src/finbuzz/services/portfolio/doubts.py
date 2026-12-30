"""What looks like a slip in holdings that are about to be saved.

Each doubt is a sentence for the question before saving. None changes a row: the person knows what
they own. The sentences name holdings, so they are sealed together with them.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from datetime import date, timedelta
from decimal import Decimal

from finbuzz.data.contracts import BY_UNIT, DataGap
from finbuzz.files.private import name_key
from finbuzz.services.kit import Context
from finbuzz.services.portfolio.content import Draft, Row
from finbuzz.services.portfolio.store import counted_on
from finbuzz.services.priced import priced_only
from finbuzz.services.risk.common import RECENT_DAYS

HIGH, LOW = 5, 8
"""A cost of 1,400 typed with a digit too many is about ten times the price, and more or less than
that where the price moved since. Five times above it, or an eighth of it, is where a slip is more
likely than a crash or a fortune."""
OTHER = 2
"""A price of the same day that is so many times off is usually that of another security."""
OLD = 30
"""Days after which people have often bought or sold since."""
NAMED = 8


def find(ctx: Context, made: Draft, before: dict | None, today: date) -> list[str]:
    """`before` is the version that this one takes the place of."""
    return [
        *_of_the_file(made), *_day(made, today), *_twice(made.rows), *_prices(ctx, made, today),
        *(_changed(before, made) if before else []),
    ]  # fmt: skip


def _of_the_file(made: Draft) -> list[str]:
    said = []
    if lost := made.unmatched:
        said.append(f"Not found in the list of securities, so without a price and a sector: "
                    f"{_named(r.name or r.isin or r.symbol for r in lost)}.")  # fmt: skip
    if made.unused:
        said.append(f"{len(made.unused)} rows or cells of the file could not be used. They are "
                    "listed under unused, and a holding may be missing.")  # fmt: skip
    if made.holes == "total_differs" or made.doubt == "total_differs":
        said.append("The total in the file is not the sum of its rows, so a holding may be missing "
                    "or wrong.")  # fmt: skip
    if "hidden_cells" in (made.holes, made.doubt):
        said.append("The file has hidden rows or columns. What stands in them is not used.")
    if made.doubt == "currency_unknown":
        said.append("The file does not name its currency. The amounts count as money of the market "
                    "that you chose.")  # fmt: skip
    if made.doubt == "date_unknown" and made.as_of is None:
        said.append("The file does not say of which day it is. The day of saving counts, unless "
                    "you enter another one.")  # fmt: skip
    return said


def _day(made: Draft, today: date) -> list[str]:
    age = (today - made.as_of).days if made.as_of else 0
    if age <= OLD:
        return []
    return [f"These are the holdings of {made.as_of:%d %b %Y}, {age} days ago. What you bought or "
            "sold since is not in them."]  # fmt: skip


def _twice(rows: list[Row]) -> list[str]:
    count = Counter((_key(r), name_key(r.account), r.account_id) for r in rows)
    twice = dict.fromkeys(key for (key, _, _), n in count.items() if n > 1)
    if not twice:
        return []
    return [f"In more than one row for the same account, and every row counts: {_named(twice)}."]


def _prices(ctx: Context, made: Draft, today: date) -> list[str]:
    """No price is named here, so nothing of the market data goes into the question."""
    rows = [r for r in made.rows if not r.why and r.kind in BY_UNIT]
    rows = [r for r in rows if r.average_cost or r.price]
    if not rows:
        return []
    days = [r.price_day for r in rows if r.price and r.price_day]
    since = min([*days, today]) - timedelta(RECENT_DAYS)
    # A reader of its own, so that these prices do not become a source of the saved holdings.
    other = Context(ctx.run, ctx.data._data, ctx.prefix)
    names = sorted({r.symbol for r in rows})
    try:
        bars, _ = priced_only(*other.data.many_bars(names, since, market=made.market,
                                                    adjusted=False))  # fmt: skip
    except DataGap:
        bars = {}
    said = []
    for r in rows:
        if r.symbol not in bars:
            continue
        line = bars[r.symbol].rows
        if way := _off(r.average_cost, line[-1].close, HIGH, LOW):
            than = "more than five times" if way > 0 else "less than an eighth of"
            said.append(f"{r.symbol}: the average cost is {than} its last price. Is it for one "
                        "share, and in the right place?")  # fmt: skip
        then = [b.close for b in line if r.price_day and b.day <= r.price_day]
        if then and _off(r.price, then[-1], OTHER, OTHER):
            said.append(f"{r.symbol}: the price in the file is far from that of the market on the "
                        "same day. It may be another security.")  # fmt: skip
    if gone := [n for n in names if n not in bars]:
        said.append(f"Without a price to compare with, so a slip in their cost was not looked for: "
                    f"{_named(gone)}.")  # fmt: skip
    return list(dict.fromkeys(said))


def _off(one: Decimal | None, close: float, high: int, low: int) -> int:
    """1 when it is so many times above the close, -1 when so many times below, 0 in between."""
    if not one or not close:
        return 0
    part = float(one) / close
    return 1 if part >= high else -1 if part <= 1 / low else 0


def _changed(before: dict, made: Draft) -> list[str]:
    old, new = _counts(Draft.model_validate(before["content"]).rows), _counts(made.rows)
    said = [
        *(f"{k} from {old[k].normalize():f} to {new[k].normalize():f}"
          for k in old if k in new and old[k] != new[k]),
        *(f"{k} is no longer there" for k in old if k not in new),
        *(f"{k} is new" for k in new if k not in old),
    ]  # fmt: skip
    if not said:
        return []
    return [f"Compared with version {before['version']} of {counted_on(before):%d %b %Y}: "
            f"{_named(said, '; ')}."]  # fmt: skip


def _counts(rows: list[Row]) -> dict[str, Decimal]:
    held: dict[str, Decimal] = {}
    for row in rows:
        held[_key(row)] = held.get(_key(row), Decimal(0)) + row.quantity
    return held


def _key(row: Row) -> str:
    return row.symbol or row.isin or row.name


def _named(names: Iterable[str], between: str = ", ") -> str:
    every = list(names)
    more = f" and {len(every) - NAMED} more" if len(every) > NAMED else ""
    return between.join(every[:NAMED]) + more
