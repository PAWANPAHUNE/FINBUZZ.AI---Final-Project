"""What looks like a slip in a trade that somebody wants to save. Each finding is a question to the
person, never a refusal: the market can do strange things, and then the person says yes.

A key is a fixed sentence without a figure, the value the same with the figures.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from finbuzz.data.contracts import Bar, DataGap
from finbuzz.finance.money import far_away
from finbuzz.services.kit import Context
from finbuzz.services.saving import local_day
from finbuzz.services.theses.ledger import OPEN, Deal, sign
from finbuzz.services.theses.store import LIVE
from finbuzz.services.words import show

FAR = Decimal(20)
"""Percent from the plan or the last close. The widest price band of an Indian share."""
BESIDE = Decimal(2)
"""Percent outside the lowest and highest price of the day. Sources differ by less."""
OUT_OF_REACH = Decimal(300)
"""Percent. A target may be far, but one zero too many is nine times the price."""
LOOK_BACK = 10
AGAIN = timedelta(minutes=10)
"""The same deal within this time may be a second press, a reload or a second tab."""
MONEY = {"IN": "INR", "US": "USD"}
Doubts = dict[str, str]


def of_trade(
    ctx: Context, row: dict, deal: Deal, *, first: bool = False, splits: Decimal = Decimal(1)
) -> tuple[Doubts, str]:
    """The doubts about a purchase or a sale, and why its price was not compared, if so. `splits`:
    shares for one since that day. The plan is on the new count, the price on the old one."""
    found, money = {}, MONEY[row["market"]]
    if deal.day > local_day(row["market"]):
        return found, ""  # It is refused in any case, so nothing is asked.
    plan = row["planned_entry"] * splits if first and row["planned_entry"] else None
    if plan and (away := far_away(deal.price, plan)) > FAR:
        found["The price is far from your planned entry"] = (
            f"The price {show(deal.price, money)} is {away:.0f}% from your planned entry of "
            f"{show(plan, money)}"
        )
    if _was_closed(ctx, deal.day, row["market"]):
        found["The exchange was closed on that day"] = (
            f"The exchange was closed on {deal.day:%A, %d %B %Y}"
        )
    if row["point_value"] != 1:
        return found, "it is not the price of the share itself"
    try:
        found |= _of_price(deal, _prices(ctx, row, deal.day), money)
    except DataGap as gap:
        return found, gap.reason
    return found, ""


def of_copy(ctx: Context, idea: dict, deal: Deal, kinds: tuple[str, ...]) -> Doubts:
    """The same purchase or sale of this share was saved a moment ago, or by the same form."""
    with ctx.space() as conn:
        found = conn.execute(
            "SELECT e.saved_at > now() - %(soon)s AS soon, "
            "ceil(extract(epoch FROM now() - e.saved_at) / 60) AS minutes "
            "FROM thesis_events e JOIN theses t ON t.id = e.thesis_id "
            "WHERE t.symbol = %(symbol)s AND t.market = %(market)s AND t.short = %(short)s "
            "AND e.kind = ANY(%(kinds)s) AND e.quantity = %(quantity)s AND e.price = %(price)s "
            f"AND e.day = %(day)s AND {LIVE} AND NOT starts_with(e.key, %(mine)s) "
            "AND (e.saved_at > now() - %(soon)s OR EXISTS (SELECT 1 FROM runs a JOIN runs b "
            "ON a.once = b.once WHERE b.id = %(run)s AND a.id::text = split_part(e.key, ':', 1))) "
            "ORDER BY e.saved_at DESC LIMIT 1",
            {"soon": AGAIN, "kinds": list(kinds), "quantity": deal.quantity, "price": deal.price,
             "day": deal.day, "mine": f"{ctx.run.id}:{ctx.prefix}", "run": ctx.run.id,
             **{k: idea[k] for k in ("symbol", "market", "short")}},
        ).fetchone()  # fmt: skip
    if found is None:
        return {}
    what = "purchase" if ("opened" in kinds) != idea["short"] else "sale"
    ago = "a minute ago" if found["minutes"] <= 1 else f"{found['minutes']:.0f} minutes ago"
    when = ago if found["soon"] else "from the same form"
    same = f"The same {what}, {deal.quantity:f} shares at {show(deal.price, MONEY[idea['market']])}"
    asks = f"A yes counts it as a second {what}"
    return {f"The same {what} is saved already. {asks}": f"{same}, was saved {when}. {asks}"}


def _was_closed(ctx: Context, day: date, market: str) -> bool:
    try:
        return not ctx.data.trading_days(day, day, market=market)
    except DataGap:
        return False  # Nobody knows, so nothing is said.


def _prices(ctx: Context, row: dict, day: date) -> Bar:
    bars = ctx.data.bars(
        row["symbol"], day - timedelta(LOOK_BACK), day, market=row["market"], adjusted=False
    )
    return bars.last


def _of_price(deal: Deal, bar: Bar, money: str) -> Doubts:
    price, low, high = deal.price, Decimal(str(bar.low)), Decimal(str(bar.high))
    if bar.day == deal.day and low > 0:
        room = 1 + BESIDE / 100
        if low / room <= price <= high * room:
            return {}
        return {"The price is outside the prices of that day": (
            f"The price {show(price, money)} is outside the prices of that day, "
            f"{show(low, money)} to {show(high, money)}"
        )}  # fmt: skip
    last = Decimal(str(bar.close))
    if last <= 0 or (away := far_away(price, last)) <= FAR:
        return {}
    return {"The price is far from the last close": (
        f"The price {show(price, money)} is {away:.0f}% from the last close, "
        f"{show(last, money)} on {bar.day:%d %b %Y}"
    )}  # fmt: skip


def of_plan(
    ctx: Context, row: dict, stop: Decimal | None, target: Decimal | None, today: date
) -> Doubts:
    """A new stop or target (None: not changed) of an open trade that the price has passed already,
    that lie on the wrong side of each other, or a target that is out of reach."""
    found, money, side = {}, MONEY[row["market"]], sign(row)
    beyond, short_of = ("above", "below") if side > 0 else ("below", "above")
    new_stop, new_target = stop, target
    stop, target = (new or row[name] for name, new in (("stop", stop), ("target", target)))
    if stop is not None and target is not None and (stop - target) * side >= 0:
        found["The stop is beyond the target"] = (
            f"The stop {show(stop, money)} is {beyond} the target of {show(target, money)}"
        )
    if row["status"] not in OPEN or row["point_value"] != 1:
        return found
    try:
        bar = _prices(ctx, row, today)
    except DataGap:
        return found
    last = Decimal(str(bar.close))
    if last <= 0:
        return found
    if new_target and (new_target - last) * side <= 0:
        found["The target is passed already"] = (
            f"The target {show(new_target, money)} is {short_of} the last price, "
            f"{show(last, money)} on {bar.day:%d %b %Y}"
        )
    elif new_target and (away := far_away(new_target, last)) > OUT_OF_REACH:
        found["The target is very far from the last price"] = (
            f"The target {show(new_target, money)} is {away:.0f}% from the last price, "
            f"{show(last, money)} on {bar.day:%d %b %Y}"
        )
    if new_stop and (new_stop - last) * side >= 0:
        found["The stop is beyond the last price, so it would act at once"] = (
            f"The stop {show(stop, money)} is {beyond} the last price, {show(last, money)} on "
            f"{bar.day:%d %b %Y}, so it would act at once"
        )
    return found


def of_split(events: list[dict], day: date) -> Doubts:
    same = [e for e in events if e["kind"] == "split" and e["day"] == day]
    if not same:
        return {}
    text = "You have already recorded a split or bonus for that day"
    factors = " and ".join(f"{Decimal(e['details']['factor']):f}" for e in same)
    return {text: f"{text}, with {factors} shares for one"}
