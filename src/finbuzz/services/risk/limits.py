"""Your own risk limits. A change is a new row, so what applied on a day can be read back."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date, timedelta
from decimal import Decimal

import psycopg
from psycopg.types.json import Jsonb
from pydantic import ConfigDict, Field

from finbuzz.data.contracts import DataGap
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Given, Table, capability
from finbuzz.services.risk.common import MARKET, MONEY, SERVICE, Market, Percent, Positive
from finbuzz.services.saving import TYPED, ask_first, local_day, save
from finbuzz.services.words import show


class RiskLimits(Given):
    model_config = ConfigDict(json_schema_extra={"yours": "limits"})

    account: Positive = Field(description="Value of your trading account in this market")
    daily_loss: Percent = Field(
        Decimal(2), gt=0, description="Stop for the day after losing this percent of the account"
    )
    weekly_loss: Percent = Field(
        Decimal(5), gt=0, description="Stop for the week after losing this percent"
    )
    monthly_loss: Percent = Field(
        Decimal(8), gt=0, description="Stop for the month after losing this percent"
    )
    losing_streak: int = Field(2, ge=1, le=50, description="Pause after this many losses in a row")
    pause_sessions: int = Field(
        1, ge=1, le=30, description="Full trading days to pause after such a row of losses"
    )
    risk_per_trade: Percent = Field(
        Decimal(1), gt=0, description="Most you may lose in one trade, in percent of the account"
    )
    most_position: Percent = Field(
        Decimal(20), gt=0, description="Most money in one share, in percent of the account"
    )
    calm_hours: int = Field(
        24, ge=1, le=720, description="No new trade within this many hours after a loss"
    )
    event_days: int = Field(
        3, ge=0, le=60, description="Look twice when results are due within this many days"
    )
    market: Market = MARKET


LOSS_LIMITS = {"day": "daily_loss", "week": "weekly_loss", "month": "monthly_loss"}
# Which way lets more through. "money": the percent times the account, so both count.
LOOSER = {
    "account": "up", **dict.fromkeys(LOSS_LIMITS.values(), "money"), "losing_streak": "up",
    "pause_sessions": "down", "risk_per_trade": "money", "most_position": "money",
    "calm_hours": "down", "event_days": "down",
}  # fmt: skip


def newest(conn: psycopg.Connection, market: str) -> RiskLimits | None:
    row = conn.execute(
        "SELECT limits, made_from FROM risk_limits WHERE limits ->> 'market' = %s "
        "ORDER BY id DESC LIMIT 1",
        (market,),
    ).fetchone()
    return RiskLimits.model_validate(row["limits"]) if row else None


def _put(conn: psycopg.Connection, key: str, given: RiskLimits) -> dict:
    conn.execute(
        "INSERT INTO risk_limits (tenant_id, key, limits) VALUES (current_tenant(), %s, %s) "
        "ON CONFLICT (tenant_id, key) DO NOTHING",
        (key, Jsonb(given.model_dump(mode="json"))),
    )
    return given.model_dump()


def _whose(name: str, value: object) -> str:
    """A box that was left empty has the usual value, and the person must see that it counts."""
    return "the usual value" if value == RiskLimits.model_fields[name].default else ""


def _judge_by_the_old(ctx: Context, given: RiskLimits) -> None:
    """New limits forgive nothing: a stop that the old ones ask for is saved first."""
    from finbuzz.services.risk.breaker import assess

    with ctx.space() as conn:
        old = newest(conn, given.market)
    if old is None or old == given:
        return
    made = assess(ctx, given.market)
    against = list(made.reasons) if made.blind or made.state in ("HALTED", "COOLDOWN") else []
    against += _still_fresh(ctx, old)
    if problem := refused(old, given, against, made.at_least):
        raise CannotDo(problem, "not_now")


def _still_fresh(ctx: Context, old: RiskLimits) -> list[str]:
    """Losses and results that the old limits still look at."""
    from finbuzz.services.risk import losses
    from finbuzz.services.theses import store

    today = local_day(old.market)
    with ctx.space() as conn:
        lost = losses.just_lost(conn, old.market, old.calm_hours)
        held = store.listing(conn, statuses=(*store.OPEN, *store.WAITING), market=old.market)
    found = [f"a loss in {', '.join(lost)} in the last {old.calm_hours} hours"] if lost else []
    symbols = {row["symbol"] for row in held}
    try:
        events = ctx.data.events(today, today + timedelta(old.event_days), market=old.market)
    except DataGap:
        # `event_days` keeps the old days in force, whatever is not known here.
        events = []
    return found + [
        f"{e.title} of {e.symbol} on {e.day:%d %b}" for e in events
        if old.event_days and e.symbol in symbols and e.kind != "holiday"
    ]  # fmt: skip


def refused(
    old: RiskLimits, new: RiskLimits, against: Sequence[str], lost: Mapping[str, float]
) -> str:
    """Why these limits cannot be saved now, or "". `lost` is the loss of each period."""
    loose = [n for n in RiskLimits.model_fields if n != "market" and _looser(n, old, new)]
    why = [
        *against,
        *(f"there is a loss this {period}" for period, name in LOSS_LIMITS.items()
          if name in loose and lost[period] > 0),
    ]  # fmt: skip
    if not loose or not why:
        return ""
    names = ", ".join(n.replace("_", " ") for n in loose)
    return (
        f"these limits cannot be made looser now ({names}): {'; '.join(why)}. "
        "Tighter limits can be saved at any time"
    )


def _looser(name: str, old: RiskLimits, new: RiskLimits) -> bool:
    before, after = getattr(old, name), getattr(new, name)
    way = LOOSER.get(name)
    if way == "money":
        return new.account * after > old.account * before
    # Without a direction any change counts as looser.
    return after > before if way == "up" else after < before if way == "down" else after != before


def _changes(old: RiskLimits | None, new: RiskLimits, *, looser: bool = False) -> list[str]:
    """What is different from the limits of now, all of it or only what lets more through."""
    if old is None:
        return []
    return [
        f"{name.replace('_', ' ')} from {show(float(getattr(old, name)))} to "
        f"{show(float(getattr(new, name)))}"
        for name in RiskLimits.model_fields
        if getattr(old, name) != getattr(new, name) and (not looser or _looser(name, old, new))
    ]


def _ask_if_looser(ctx: Context, given: RiskLimits) -> None:
    """A page that was opened earlier still holds the limits of then. It must not bring them back
    unseen."""

    def look(other: Context) -> tuple[dict[str, str], str]:
        with other.space() as conn:
            loose = _changes(newest(conn, given.market), given, looser=True)
        said = "This makes your limits looser"
        return ({said: f"{said}: {', '.join(loose)}"} if loose else {}), ""

    ask_first(ctx, "limits", look)


def event_days(conn: psycopg.Connection, market: str, day: date) -> int:
    """How far to look for results. A shorter time begins only when the longer one is over."""
    rows = conn.execute(
        "SELECT limits, at, made_from FROM risk_limits WHERE limits ->> 'market' = %s "
        "ORDER BY id DESC LIMIT 500",
        (market,),
    ).fetchall()
    if not rows:
        return 0
    held = [RiskLimits.model_validate(r["limits"]).event_days for r in rows]
    ended = [local_day(market, r["at"]) for r in rows]
    left = [(end - day).days + days for end, days in zip(ended, held[1:], strict=False)]
    return max(held[0], *left, 0)


@capability(
    id="risk.set_limits", service=SERVICE, title="Your risk limits",
    does="Saves how much you may lose in a trade, a day, a week and a month",
    items=("X-AT-054",), writes=True, private=True, example={"account": 500000},
)  # fmt: skip
def set_limits(ctx: Context, given: RiskLimits) -> Answer:
    _judge_by_the_old(ctx, given)
    _ask_if_looser(ctx, given)
    today = local_day(given.market)
    with ctx.space() as conn:
        before = newest(conn, given.market)
    saved = save(ctx, "limits", lambda c, key: _put(c, key, given), TYPED)
    ctx.own("your risk limits")
    money = MONEY[given.market]
    part, changed = given.account / 100, _changes(before, given)
    return Answer(
        headline="Your risk limits are saved.",
        facts=[
            Fact(label="Most to lose in one trade", value=float(given.risk_per_trade * part),
                 unit=money),
            Fact(label="Stop for the day at a loss of", value=float(given.daily_loss * part),
                 unit=money),
            Fact(label="Stop for the week at a loss of", value=float(given.weekly_loss * part),
                 unit=money),
            Fact(label="Stop for the month at a loss of", value=float(given.monthly_loss * part),
                 unit=money),
        ],
        tables=[Table(
            title="All your limits", columns=["Limit", "Value", "Whose"],
            rows=[[n.replace("_", " ").capitalize(), float(v), _whose(n, v)]
                  for n, v in given if n != "market"],
        )],
        notes=[*([f"Changed: {', '.join(changed)}."] if changed else []),
               "The usual values are those of the original skill, chosen on US data. They are not "
               "tested for India. They count like your own until you change them.",
               "A stop that is running now stays until its time is over, whatever you change.",
               *([f"Until {today + timedelta(before.event_days):%d %b} the old {before.event_days} "
                  "days before results still count."]
                 if before and before.event_days > given.event_days else [])],
        data=saved, market=given.market,
    )  # fmt: skip
