"""Is the exchange open on a day, and which days are holidays?"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

from finbuzz.data import periods, rule_topics, rule_words, rulebook
from finbuzz.data.contracts import DataGap, Market, Rule
from finbuzz.services import saving
from finbuzz.services.data_look import day
from finbuzz.services.kit import Answer, Context, Fact, Table
from finbuzz.services.rule_text import RULE_COLUMNS, row

AHEAD = timedelta(12)
"""Longer than any row of closed days, to find the next open one."""
US_MONTHS = {"Christmas": 12, "Independence Day": 7, "Maharashtra Day": 9, "Good Friday": 0}
"""Holidays of both countries, and their month over there: Labour Day is in September. Good Friday
has no fixed month, so the list of the whole year is shown."""
HOLIDAYS: dict[str, Market] = {"calendar.in.holidays": "IN", "calendar.us.holidays": "US"}
EXTRA = {"IN": "calendar.in.extra_days", "US": "calendar.us.extra_days"}


def open_or_closed(
    ctx: Context, question: str, day_given: date | None, heard: rule_words.Read
) -> Answer | None:
    """Is the market open tomorrow? Nothing when the question is not about one day."""
    try:
        named = day_given or (heard.day if heard.moved and not heard.festival else None) or (
            None if heard.festival else rulebook.day_in(heard.asked))  # fmt: skip
    except DataGap:
        return None  # A year alone: which holidays has it?
    market: Market = "US" if "foreign" in heard.words else "IN"
    name = f"calendar.{market.lower()}.holidays"
    asked = heard.festival or named or (heard.dated and not heard.last_year)
    if not asked and rule_topics.about_a_period(heard) and (held := _period(question, heard)):
        found = _one_of(ctx, held, heard, market)
        return _one_day(ctx, found, name) if found else holidays(ctx, question, None, name, heard)
    if not rule_topics.about_a_day(heard, named):
        return None
    if market == "US" and not named and heard.festival in US_MONTHS:
        heard.month = US_MONTHS[heard.festival]
        return holidays(ctx, question, None, name, heard)
    if heard.festival and not day_given:
        named = _festival(ctx, heard, question) if market == "IN" else None
        if not named:
            return None
    on = named or heard.day or saving.local_day(market)
    return _one_day(ctx, on, name)


def _period(question: str, heard: rule_words.Read) -> tuple[date, date] | None:
    return periods.named(question, saving.local_day("IN"), heard.month)


def _one_of(
    ctx: Context, held: tuple[date, date], heard: rule_words.Read, market: Market
) -> date | None:
    """Monday of next week, or the day of a weekend that tells most. None: the whole period."""
    if periods.is_weekend(held):
        return next((d for d in held if d in _extra(ctx, market, d)), held[0])
    if heard.day and periods.is_week(held):
        return held[0] + timedelta(heard.day.weekday())
    return None


def _festival(ctx: Context, heard: rule_words.Read, question: str) -> date | None:
    """The day of a festival in the year of the question, or the next one that comes, or a day
    beside it."""
    today, name = saving.local_day("IN"), heard.festival
    years = {int(y) for y in rulebook.YEAR.findall(question)} or (
        {today.year - 1} if heard.last_year else {today.year, today.year + 1})  # fmt: skip
    days = [on for y in sorted(years) for on, said in _names(ctx, y).items() if name in said]
    meant = [d + timedelta(heard.apart) for d in days]
    return next((d for d in meant if d >= today or len(years) == 1), None)


def _names(ctx: Context, year: int, market: Market = "IN") -> dict[date, str]:
    """What the exchange calls the holidays of a year. Empty when Finbuzz has no names."""
    if market != "IN":
        return {}
    try:
        listed = ctx.data.rule("calendar.in.festivals", date(year, 1, 1))
    except DataGap:
        return {}
    return {date.fromisoformat(on): name for on, name in listed.value}


def holidays(
    ctx: Context, question: str, day_given: date | None, name: str, heard: rule_words.Read
) -> Answer:
    """Is the exchange open on that day? Without a day: the holidays of that week, month or year."""
    year = rulebook.YEAR.findall(question)
    try:
        asked = day_given or rulebook.day_in(heard.asked)
    except DataGap:
        if len(set(year)) != 1:
            raise
        asked = None
    if asked:
        return _one_day(ctx, asked, name)
    market, today = HOLIDAYS[name], saving.local_day("IN")
    held = _period(question, heard)
    on = held[0] if held else date(int(year[0]), 1, 1) if year else today
    listed = ctx.data.rule(name, on)
    days, names = [date.fromisoformat(d) for d in listed.value], _names(ctx, on.year, market)
    headline = f"{len(days)} weekdays of {on.year} are trading holidays in {_country(market)}."
    if held and not periods.is_year(held):
        headline = _in_period(ctx, name, held)
    elif on.year == today.year:
        headline += _next_holiday(ctx, name, days, today)
    return Answer(
        headline=headline,
        facts=[Fact(label=f"Trading holidays in {on.year}", value=len(days))],
        tables=_day_tables(listed, days, on, market, names),
        data={"rules": [listed.model_dump(mode="json", exclude={"source"})]},
        output_class="data", as_of=listed.source.retrieved_at, market=market,
    )  # fmt: skip


def _in_period(ctx: Context, name: str, held: tuple[date, date]) -> str:
    """A week can lie in two years, and each year has a list of its own."""
    first, last = held
    market, said = HOLIDAYS[name], []
    for year in range(first.year, last.year + 1):
        names = _names(ctx, year, market)
        for on in map(date.fromisoformat, ctx.data.rule(name, date(year, 1, 1)).value):
            if first <= on <= last:
                said.append(f"{on:%A}, {day(on)}" + (f" ({names[on]})" if on in names else ""))
    week = periods.is_week(held)
    when = f"from {day(first)} to {day(last)}" if week else f"in {first:%B %Y}"
    if not said:
        return f"No weekday {when} is a trading holiday in {_country(market)}."
    return f"Trading holidays in {_country(market)} {when}: {'; '.join(said)}."


def _next_holiday(ctx: Context, name: str, days: list[date], today: date) -> str:
    if coming := [d for d in days if d >= today]:
        return f" The next is {coming[0]:%A}, {day(coming[0])}."
    try:
        first = ctx.data.rule(name, date(today.year + 1, 1, 1)).value[0]
    except DataGap:
        return " None is left this year."
    first = date.fromisoformat(first)
    return f" None is left this year; the next is {first:%A}, {day(first)}."


def _one_day(ctx: Context, on: date, name: str) -> Answer:
    market = HOLIDAYS[name]
    listed = ctx.data.rule(name, on)
    days = [date.fromisoformat(d) for d in listed.value]
    held = ctx.data.trading_days(on, on, market=market)
    notes, is_open, extra = [*held.notes], bool(held), on in _extra(ctx, market, on)
    if is_open and on in days and not extra:
        return _disputed(listed, on, market)
    why = "the exchange is open" if is_open else (
        "the exchange is closed, it is a weekend" if on.weekday() > 4 and on not in days
        else "the exchange is closed, it is a trading holiday")  # fmt: skip
    names = _names(ctx, on.year, market)
    called = f" ({names[on]})" if on in names else ""
    more = _hours(ctx, on, market, extra) if is_open else _opens_next(ctx, on, market)
    return Answer(
        headline=f"{on:%A}, {day(on)}{called}: {why}.{more}",
        facts=[Fact(label=f"Open on {day(on)}", value=is_open)],
        tables=_day_tables(listed, days, on, market, names),
        notes=notes, data={"rules": [listed.model_dump(mode="json", exclude={"source"})]},
        output_class="data", as_of=listed.source.retrieved_at, market=market,
    )  # fmt: skip


def _hours(ctx: Context, on: date, market: Market, extra: bool) -> str:
    """When shares trade on that day, and for today also whether they do so now."""
    if market != "IN":
        return ""
    try:
        if extra:
            found = ctx.data.rule("hours.muhurat", on)
            if f"{on.day} {on:%B %Y}" in found.unit:
                return f" Shares trade from {found.value} Indian time only."
            return " It is a special session: the exchange names its hours."
        hours = str(ctx.data.rule("hours.shares", on).value)
    except DataGap:
        return ""
    text = f" Shares trade from {hours} Indian time."
    if on != saving.local_day("IN"):
        return text
    opens, closes = (time.fromisoformat(t) for t in hours.split(" to "))
    clock: datetime = saving.now("IN")
    if clock.time() < opens:
        return f"{text} Trading has not begun yet."
    return text + (" It is open now." if clock.time() < closes else " For today it is over.")


def _opens_next(ctx: Context, on: date, market: Market) -> str:
    if on < saving.local_day(market):
        return ""
    try:
        coming = ctx.data.trading_days(on + timedelta(1), on + AHEAD, market=market)
    except DataGap:
        return ""
    return f" It opens again on {coming[0]:%A}, {day(coming[0])}." if coming else ""


def _extra(ctx: Context, market: Market, on: date) -> list[date]:
    """Days with a session although it is a holiday, such as the evening of Diwali."""
    try:
        return [date.fromisoformat(d) for d in ctx.data.rule(EXTRA[market], on).value]
    except DataGap:
        return []


def _country(market: Market) -> str:
    return "India" if market == "IN" else "the United States"


def _day_tables(
    listed: Rule, days: list[date], on: date, market: Market, names: dict[date, str]
) -> list[Table]:
    source = [[*row(listed)[:1], f"{len(days)} days", *row(listed)[2:]]]
    return [
        Table(title=f"Trading holidays in {_country(market)}, {on.year}",
              columns=["Day", "Weekday", "Holiday"],
              rows=[[d, f"{d:%A}", names.get(d, "")] for d in days]),
        Table(title="Where this comes from", columns=RULE_COLUMNS, rows=source),
    ]  # fmt: skip


def _disputed(listed: Rule, on: date, market: Market) -> Answer:
    """Some sources write a price for a day without trading, so a price is no proof against the
    list. And the list may be wrong. Neither is passed on as the truth."""
    return Answer(
        headline=f"{on:%A}, {day(on)}: the list of trading holidays has this day, but there are "
        "prices for it. Finbuzz cannot tell which is right.",
        facts=[Fact(label="On the list of trading holidays", value=True),
               Fact(label="Has prices", value=True)],
        tables=[Table(title="Where this comes from", columns=RULE_COLUMNS, rows=[row(listed)])],
        notes=["Look at the exchange's own list before you rely on it."],
        output_class="data", as_of=listed.source.retrieved_at, market=market,
        status="partial", reason_code="holiday_disputed",
    )  # fmt: skip


# Days that follow from a rule


def days_of(ctx: Context, rules: dict[str, Rule], on: date) -> list[Fact]:
    """The very day, where a rule only counts days or names a weekday."""
    try:
        if days := rules.get("settlement.equity_days"):
            return _paid(ctx, on, int(days.value))
        return [fact for name, label in EXPIRES.items() if (rule := rules.get(name))
                for fact in _expiry(ctx, on, str(rule.value), label)]  # fmt: skip
    except DataGap:
        return []  # The holidays of that year are not known yet, so no day is named.


EXPIRES = {"fo.expiry_weekday.nse": "Nifty 50", "fo.expiry_weekday.bse": "Sensex"}
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday")


def _paid(ctx: Context, on: date, count: int) -> list[Fact]:
    end = on + AHEAD * (count + 1)
    sold = ctx.data.trading_days(on, end, market="IN")[0]
    paid = _usual_days(ctx, sold + timedelta(1), end)[count - 1]
    return [Fact(label="Sold on this trading day", value=day(sold)),
            Fact(label="Settled on", value=f"{paid:%A}, {day(paid)}",
                 how="trading days after the sale; a bank holiday can add a day")]  # fmt: skip


def _usual_days(ctx: Context, first: date, last: date) -> list[date]:
    """Without the special sessions, such as the hour of Diwali: nothing is paid or ends there."""
    held = ctx.data.trading_days(first, last, market="IN")
    return [d for d in held if d not in _extra(ctx, "IN", d)]


def _expiry(ctx: Context, on: date, weekday: str, label: str) -> list[Fact]:
    due = on + timedelta((WEEKDAYS.index(weekday) - on.weekday()) % 7)
    last = _usual_days(ctx, due - AHEAD, due)[-1]
    if last < on:  # It has gone already, because the day itself is a holiday.
        return _expiry(ctx, due + timedelta(1), weekday, label) if due > on else [
            _expires(label, last, moved=True)]  # fmt: skip
    return [_expires(label, last, moved=last != due)]


def _expires(label: str, on: date, *, moved: bool) -> Fact:
    how = "the trading day before, because that weekday is a holiday" if moved else "the next one"
    return Fact(label=f"Weekly contracts, {label}", value=f"{on:%A}, {day(on)}", how=how)
