"""Did good news stop helping a crowd that is long, or bad news stop hurting when it is short?"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from typing import Literal, NamedTuple
from zoneinfo import ZoneInfo

from pydantic import Field

from finbuzz.finance import reaction
from finbuzz.finance.crowds import Side
from finbuzz.finance.reaction import LEAST, LOOK, SESSIONS, STEP, Event, Reaction
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Given, Table, capability
from finbuzz.services.positioning.crowded import Edges, read_india, read_world
from finbuzz.services.positioning.markets import SERVICE, Place, PriceOf, Prices, prices
from finbuzz.services.rows import lines, rows_of
from finbuzz.services.words import show

INDIA, NEW_YORK = ZoneInfo("Asia/Kolkata"), ZoneInfo("America/New_York")
SETTLED = time(13, 30)
"""From here on a world future may have its price of the day already: gold about 13:30, oil about
14:30. Nobody checked at which of these times the free prices are taken."""
WINDOW = 45
"""Days. The original looks back 10, which can hardly hold three news with three trading days
each (its fault UD-10)."""
MOST_NEWS = 60
WHY = {
    "failed": "Good news for the crowd no longer moves the price its way.",
    "paid_the_crowd": "The price still pays the crowd after its news.",
    "mixed": "The reactions are mixed, which proves nothing.",
    "too_few_news": "There are too few separate news to judge.",
}


class News(Given):
    day: date = Field(description="Day in India on which it came out")
    good_for: Literal["rise", "fall"] = Field(
        description="What it should have done to the price: rise or fall. Your own judgement"
    )
    what: str = Field(min_length=1, max_length=200, description="The news in a few words")
    time: str | None = Field(
        None, pattern=r"^([01]?\d|2[0-3])[:.][0-5]\d$", description="Time in India, as 19:30. "
        "Without it two days are possible and the weaker one counts"
    )  # fmt: skip
    link: str = Field("", max_length=500, description="Where you read it")


NEWS = rows_of(News, "day", "good_for", "what", "time", "link")
NEWS_HELP = (
    "News of the last weeks, one on each line with semicolons between, as: 2026-12-04; rise; RBI "
    "cut the repo rate; 10:00. Say for each whether it was good for a rise or a fall"
)


class NewsInput(PriceOf, Edges):
    market: Place | None = Field(None, description="A market with position reports. Empty for "
                                 "another price, such as an Indian share")  # fmt: skip
    crowd: Literal["long", "short"] | None = Field(
        None, description="Where most stand. Empty: from the position reports of the market"
    )
    news: NEWS = lines(NEWS_HELP, MOST_NEWS, needed=True)
    window: int = Field(
        WINDOW, ge=5, le=180, description="Count news of this many days before today"
    )
    least: int = Field(
        LEAST, ge=3, le=20, description="Separate news needed for a judgement; never fewer than 3"
    )


class Seen(NamedTuple):
    """One piece of news and what became of it."""

    news: News
    first: date | None
    change: float | None
    move: float | None
    says: str


def side_of(ctx: Context, given: NewsInput) -> Side:
    if given.crowd:
        return given.crowd
    if given.market is None:
        raise CannotDo("say where the crowd stands: long or short", "no_crowd")
    read = (read_india(ctx, "fii", given.on, given) if given.market == "nifty50"
            else read_world(ctx, given.market, given.on, given))  # fmt: skip
    if read.side is None:
        raise CannotDo(
            f"{read.title} is not crowded (place {show(round(read.index, 1))} of 100), so there is "
            "no crowd to disappoint. Choose the side yourself to look anyway", "not_crowded",
        )  # fmt: skip
    return read.side


@capability(
    id="positioning.news_reaction", service=SERVICE, title="Did the news still help the crowd?",
    does="Checks whether the price moved against a crowd after news that should have pleased it, "
    "by more than chance", items=("skill:news-reaction-failure-analyzer",),
    example={"symbol": "RELIANCE", "crowd": "long",
             "news": "2026-12-01; rise; Results above all estimates; 18:30\n"
                     "2026-12-08; rise; Tariffs raised\n2026-12-15; rise; New order won"},
)  # fmt: skip
def news_reaction(ctx: Context, given: NewsInput) -> Answer:
    side = side_of(ctx, given)
    found, seen, held = react(ctx, given, side, given.day())
    return Answer(
        headline=headline(held.title, side, found, given.least), facts=facts(found, given.least),
        tables=[table(seen)], notes=[*notes(given), *held.notes()],
        data={"state": found.state, "why": found.why, "sure": found.sure, "drift": found.drift,
              "separate": found.groups, "crowd": side},
        status="ok" if found.state != "unknown" else "partial",
        reason_code="" if found.state != "unknown" else "too_few_news",
        as_of=held.days[-1].day, market=held.market,
    )  # fmt: skip


def react(
    ctx: Context, given: NewsInput, side: Side, on: date
) -> tuple[Reaction, list[Seen], Prices]:
    ctx.own("the news you entered")
    since = on - timedelta(given.window)
    # 60 changes before the oldest news need about 90 days, and holidays some more.
    held = prices(ctx, given.market, given, since - timedelta(LOOK * 2), on)
    days = [d.day for d in held.days]
    inside = sum(since <= d <= on for d in days)
    if inside < given.least * SESSIONS:
        raise CannotDo(
            f"the last {given.window} days hold {inside} trading days. {given.least} separate news "
            f"with {SESSIONS} days each need {given.least * SESSIONS}. Take a longer time",
            "window_too_short",
        )  # fmt: skip
    closes = [d.close for d in held.days]
    events, seen = [], []
    for number, news in enumerate(sorted(given.news, key=lambda n: (n.day, n.time or ""))):
        seen.append(_one(news, days, closes, side, held.market, since, on))
        if seen[-1].move is not None:
            events.append(Event(str(number), days.index(seen[-1].first), seen[-1].move))
    groups = reaction.separate(events)
    later = {e.name for group in groups for e in group[1:]}
    seen = [s._replace(says="counts with the one before") if str(n) in later else s
            for n, s in enumerate(seen)]  # fmt: skip
    return reaction.judge(events, given.least), seen, held


def _one(
    news: News, days: list[date], closes: list[float], side: Side, market: str, since: date,
    on: date,
) -> Seen:  # fmt: skip
    if not since <= news.day <= on:
        return Seen(news, None, None, None, "outside the time you chose")
    if (news.good_for == "rise") != (side == "long"):
        return Seen(news, None, None, None, "was no good news for this crowd")
    places = [next((n for n, d in enumerate(days) if d >= counts), None)
              for counts in days_for(news, market)]  # fmt: skip
    if (late := places[-1]) is None or late + SESSIONS > len(days):
        return Seen(news, None if late is None else days[late], None, None,
                    f"has not had {SESSIONS} trading days yet")  # fmt: skip
    moves = {at: reaction.moved(closes, at, side) for at in places}
    if None in moves.values():
        return Seen(news, days[late], None, None, "has too few prices before it")
    # Of two possible days the one counts that speaks less against the crowd.
    at = max(moves, key=lambda n: moves[n])
    move = moves[at]
    said = "paid the crowd" if move >= STEP else "went against it" if move <= -STEP else "no move"
    change = (closes[at + SESSIONS - 1] / closes[at - 1] - 1) * 100
    return Seen(news, days[at], change, move, said)


def days_for(news: News, market: str) -> list[date]:
    """The market's own days whose close could first show it. Two when nobody can tell which."""
    if news.time is None:
        # An Indian day begins in the American afternoon of the day before.
        return [news.day + timedelta(n) for n in ((0, 1) if market == "IN" else (-1, 0))]
    hour, minute = map(int, news.time.replace(".", ":").split(":"))
    at = datetime.combine(news.day, time(hour, minute), INDIA)
    if market == "CRYPTO":
        return [at.astimezone(UTC).date()]
    zone, closes = (INDIA, time(15, 30)) if market == "IN" else (NEW_YORK, time(16))
    here = at.astimezone(zone)
    if market == "GLOBAL" and SETTLED <= here.time() < closes:
        return [here.date(), here.date() + timedelta(1)]
    return [here.date() + timedelta(int(here.time() >= closes))]


def first_day(news: News, market: str) -> date:
    return days_for(news, market)[0]


def headline(title: str, side: Side, found: Reaction, least: int) -> str:
    if found.state == "unknown":
        return f"Not enough to judge: {found.groups} separate news count, {least} are needed."
    good = "good" if side == "long" else "bad"
    if found.state == "yes":
        return f"{title} moved against the crowd after {good} news, by more than chance."
    return f"No proof against the crowd in {title}. {WHY[found.why]}"


def facts(found: Reaction, least: int) -> list[Fact]:
    return [
        Fact(label="Separate news that count", value=found.groups,
             how=f"news within {SESSIONS} trading days of each other count once"),
        Fact(label="News needed", value=least),
        Fact(label="Sum of the moves", value=found.drift and round(found.drift, 2),
             unit="usual moves", how="root of the number of news x average move; -1.45 or less is "
             "needed, which chance alone brings in fewer than 8 of 100 cases"),
        Fact(label="News that paid the crowd", unit="%",
             value=None if found.paid is None else round(found.paid * 100),
             how="moves of half a usual move or more; at most 25% may do so"),
        *([Fact(label="How sure", value=found.sure)] if found.state == "yes" else []),
    ]  # fmt: skip


def table(seen: list[Seen]) -> Table:
    return Table(
        title="Your news and what followed", units=["", "", "", "", "%", "usual moves", ""],
        columns=["Day", "News", "Good for a", "First trading day", "Change over 3 days",
                 "For the crowd", "Result"],
        rows=[[s.news.day, s.news.what, s.news.good_for, s.first,
               None if s.change is None else round(s.change, 2),
               None if s.move is None else round(s.move, 2), s.says] for s in seen],
    )  # fmt: skip


def notes(given: NewsInput) -> list[str]:
    bare = sum(n.time is None for n in given.news)
    return [
        "Which news you list and how you rate it decides the result. List all that mattered, also "
        "those that worked, or the check proves only your choice.",
        "News that did not pay the crowd are no proof by themselves: by chance alone about 69 of "
        "100 do not. That is why the price must have moved against the crowd.",
        *([f"{bare} of your news have no time. The market may have shown them on two days, so both "
           "days were tried and the one that speaks less against the crowd counts. With the time "
           "the answer is surer."] if bare else []),
    ]  # fmt: skip
