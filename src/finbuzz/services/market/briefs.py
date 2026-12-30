"""The morning brief and the closing review: short, and first what changed since the last one.

Code writes every sentence, and every figure in it is a reference to a saved value. No model is
asked, so both can run by themselves. A source that gives nothing is named with the day of its
newest value; nothing is put in its place.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime, time, timedelta

from pydantic import Field

from finbuzz.data.contracts import DataGap, Event
from finbuzz.data.order import INDIA
from finbuzz.finance.stories import Story, Weight
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Table, capability
from finbuzz.services.market import coach
from finbuzz.services.market.coach import Daily
from finbuzz.services.market.common import (
    INDICES,
    SERVICE,
    behind,
    local_day,
    reading_day,
    say_day,
    title,
    universe,
)
from finbuzz.services.market.looks import Lines, Missing, changed, gaps, known, last_look
from finbuzz.services.market.saves import EVENTS
from finbuzz.services.news.calendar import coming
from finbuzz.services.news.common import BY_RULE, followed, known_on
from finbuzz.services.news.monitor import CLOSE, Read, apart, collected, reports, weighed
from finbuzz.services.saving import OPENS
from finbuzz.services.theses.store import Symbol

MORNING, CLOSING = "market.morning_brief", "market.closing_review"
MOST_NEWS = 8
OLD_REGIME = 4
NEW_ENOUGH = timedelta(5)
"""A report of foreign funds this old still belongs in the evening's review, under its own day."""
"""Days after which the saved regime is called old."""


class BriefInput(Daily):
    symbols: list[Symbol] = Field(
        [], max_length=100,
        description="Shares, such as INFY, one on each line. Empty: those of your trade ideas",
    )  # fmt: skip


DATES, NEWS = "Events of your shares", "News of your shares"


def _counted(names: list[str], missing: list[Missing], what: str, *facts: Fact) -> list[Fact]:
    """The counts of a source that answered. Nobody knows the number when it did not: no zero."""
    return list(facts) if names and not any(m.what == what for m in missing) else []


def _shares(ctx: Context, asked: Sequence[str]) -> tuple[list[str], list[str]]:
    """The shares to follow and a note on them. Without any, the rest of the brief still stands."""
    try:
        names, note = followed(ctx, asked)
    except CannotDo as gap:
        return [], [f"There is no news of your shares here: {gap.reason}."]
    return names, [note] if note else []


def _dates(
    ctx: Context, names: list[str], start: date, days: int, on: date | None,
    missing: list[Missing],
) -> list[Event]:  # fmt: skip
    if not names:
        return []
    try:
        found, said = coming(ctx, names, start, days, known_on(on))
    except DataGap as gap:
        missing.append(Missing.of(DATES, gap))
        return []
    # Some dates are known, but days without a saved list may hold more.
    missing += [Missing(DATES, n) for n in said if EVENTS in n]
    return found


def _news(
    ctx: Context, names: list[str], days: int, on: date | None, missing: list[Missing]
) -> Read:
    if not names:
        return Read([], [])
    try:
        return collected(ctx, names, days, on)
    except DataGap as gap:
        missing.append(Missing.of(NEWS, gap))
        return Read([], [])


def _releases(ctx: Context, start: date, end: date, known: datetime) -> list[dict]:
    """The release days that were on the list at `known`."""
    with ctx.space() as conn:
        return conn.execute(
            "SELECT day, name, country, weight, forecast, made_from FROM release_dates "
            "WHERE at < %s AND (NOT is_gone OR gone_at >= %s) AND day BETWEEN %s AND %s "
            "ORDER BY day, weight DESC, name",
            (known, known, start, end),
        ).fetchall()


def _midnight_after(day: date) -> datetime:
    return datetime.combine(day + timedelta(1), time(), INDIA)


def _bell(day: date) -> datetime:
    """The opening of the Indian market: what is told later is not news of the night."""
    return datetime.combine(day, OPENS["IN"], INDIA)


def _market(lines: Lines, rows: dict, key: str, topic: str) -> None:
    """One sentence on a market of the board, if it is there and new."""
    row = rows.get(key)
    if not row or row["is_old"] or row["change"] is None:
        return
    level = known(row["name"], "level", row["value"], "", row["day"], row["source"])
    unit = "percentage points" if key == "us.10y" else "%"
    move = known(row["name"], "move", row["change"], unit, row["day"], row["source"])
    lines.add(topic, f"{row['name']}: level {{}}, a move of {{}}.", level, move)


def _state(lines: Lines, held: dict | None, day: date, missing: list[Missing]) -> None:
    """The regime as it was saved, with its day. It is not worked out again here."""
    if held is None:
        missing.append(Missing("Market regime", "not worked out yet: run Daily market regime"))
        return
    then = date.fromisoformat(held["day"])
    if not _is_current(held, day):
        missing.append(Missing("Market regime", "the newest one is old", then))
        return
    most = held["state"]["ceiling"]
    # Distribution days are read beside the scores: without them the limit is still whole.
    lacks = any(m["what"] != "Distribution days" for m in held.get("missing", []))
    part = ", worked out from only part of the scores" if lacks else ""
    who = title(held["index"])
    lines.add("Regime",
              f"Market regime of the {who}, worked out for {say_day(then)}: at most {{}} in "
              f"shares{part}.",
              known(who, "limit", most, "%", then, "Daily market regime"))  # fmt: skip


def _regime(ctx: Context, before: date, index: str, day: date) -> dict | None:
    """The newest saved regime of the index. An old one, or none, gives way to a current one of
    another index, which its line then names."""
    mine = last_look(ctx, coach.ID, before, index)
    if mine and _is_current(mine, day):
        return mine
    other = last_look(ctx, coach.ID, before)
    return other if other and _is_current(other, day) else mine or other


def _is_current(held: dict, day: date) -> bool:
    return (day - date.fromisoformat(held["day"])).days <= OLD_REGIME


def _regime_state(held: dict | None) -> dict:
    return {k: (held or {}).get("state", {}).get(k) for k in coach.STATES}


def _opening(moved: list[list], before: dict | None) -> str:
    if before is None:
        return "This is the first one, so there is nothing to compare."
    since = say_day(date.fromisoformat(before["day"]))
    if not moved:
        return f"No state changed since {since}."
    first = f"{moved[0][0]} went from {moved[0][1]} to {moved[0][2]}"
    more = f" and {len(moved) - 1} more" if len(moved) > 1 else ""
    return f"Changed since {since}: {first}{more}."


def _events(dated: Sequence[Event], released: Sequence[dict], start: date) -> Table:
    rows = [[e.day, e.symbol, e.kind.replace("_", " "), e.title] for e in dated]
    rows += [[r["day"], r["country"], "economy", r["name"]] for r in released]
    return Table(title="Dates ahead", columns=["Day", "Who", "Kind", "What"],
                 rows=sorted(rows, key=lambda r: (r[0], r[1], r[3])))  # fmt: skip


MORNING_STATES = {"mood": "Night in the world", "calm": "Expected fear in India", **coach.STATES}


@capability(
    id=MORNING, service=SERVICE, title="Morning brief",
    does="What changed since the last brief, how the world ended, today's events and the news of "
         "the night on your shares",
    items=("X-AT-028", "N-08", "X-DIV-01"), example={"symbols": ["INFY"]}, private=True, slow=True,
    feature="rating_or_target",
)  # fmt: skip
def morning_brief(ctx: Context, given: BriefInput) -> Answer:
    today = local_day("IN")
    day = given.on or today
    if day > today:
        raise CannotDo(f"{day:%d %b %Y} has not come yet", "future_day")
    missing: list[Missing] = []
    ctx.progress("Reading the markets of the night")
    try:
        board = ctx.call("market.board", on=day).data
        missing += [Missing(m["what"], m["why"], m["last_day"]) for m in board["missing"]]
    except (DataGap, CannotDo) as gap:
        board = {"mood": None, "calm": None, "rows": {}}
        missing.append(Missing.of("Markets of the night", gap))
    regime = _regime(ctx, day, "NIFTY50", day)
    names, whose = _shares(ctx, given.symbols)
    ctx.progress("Reading the news of the night")
    read = _news(ctx, names, 5, given.on, missing)
    news = _since_the_close(read.named, ctx, day)
    others = _since_the_close(read.others, ctx, day)
    # A past morning knows what was known then, not what came in during or after its day.
    is_past = day < today
    dated = _dates(ctx, names, day, 3, day - timedelta(1) if is_past else given.on, missing)
    released = _releases(ctx, day, day + timedelta(1),
                         _bell(day) if is_past else _midnight_after(day))  # fmt: skip
    lines = Lines()
    for key in ("NIFTY50", "SP500", "BRENT", "fx.usdinr"):
        _market(lines, board["rows"], key, "Last close" if key == "NIFTY50" else "The night")
    _state(lines, regime, day, missing)
    state = {"mood": board["mood"], "calm": board["calm"], **_regime_state(regime)}
    before = last_look(ctx, MORNING, day)
    moved = changed(MORNING_STATES, state, before["state"] if before else None)
    new = [e for e in dated if _key(e) not in set((before or {}).get("dates", []))]
    text, sources, kept = lines.written()
    trades = _trades(ctx, day)
    return Answer(
        headline=("" if trades else "The Indian market is closed today. ")
                 + _opening(moved, before),
        facts=[Fact(label="States that changed", value=len(moved)),
               *_counted(names, missing, NEWS,
                         Fact(label="Events of the night on your shares", value=len(news))),
               *_counted(names, missing, DATES,
                         Fact(label="Dates in the next days", value=len(dated) + len(released)),
                         Fact(label="Of these new", value=len(new))),
               Fact(label="Sources without new data", value=len(missing))],
        tables=[Table(title="What changed", columns=["State", "Before", "Now"], rows=moved),
                text, _events(dated, released, day),
                reports([(s, None, None) for s in news[:MOST_NEWS]], "News of the night"),
                apart(others, MOST_NEWS),
                gaps(missing), sources],
        notes=[*whose, BY_RULE, "No model wrote this. Every figure points to its saved value.",
               "News of the night is what was told from the last close to the opening bell.",
               *(["This ran after its time, so it is late."] if given.late else [])],
        status="partial" if missing else "ok", reason_code="part_missing" if missing else "",
        as_of=day, output_class="security_opinion",
        data={"day": day, "state": state, "changed": moved, "dates": [_key(e) for e in dated],
              "news": [s.first.link or s.first.title for s in news], **kept,
              "missing": [m._asdict() for m in missing], "late": given.late},
    )  # fmt: skip


def _key(e: Event) -> str:
    return f"{e.symbol}|{e.kind}|{e.day}"


def _trades(ctx: Context, day: date) -> bool:
    try:
        return day in ctx.data.trading_days(day - timedelta(10), day)
    except DataGap:
        return day.weekday() < 5


def _since_the_close(found: list[Story], ctx: Context, day: date) -> list[Story]:
    """Told after the last closing bell before that morning."""
    try:
        days = [d for d in ctx.data.trading_days(day - timedelta(12), day) if d < day]
    except DataGap:
        days = []
    last = days[-1] if days else day - timedelta(1)
    start = datetime.combine(last, CLOSE, INDIA)
    return [s for s in found if start <= s.first.at < _bell(day)]


CLOSING_STATES = {"leader": "Leading sector of the day", "buyers": "Side of foreign funds",
                  "width": "Shares that rose", **coach.STATES}  # fmt: skip


class ReviewInput(BriefInput):
    index: Symbol = Field("NIFTY50", description="Index whose members are counted")


@capability(
    id=CLOSING, service=SERVICE, title="Closing review",
    does="What changed since the last review: the day's moves, how many shares rose, sectors, "
         "fund flows and what the news did to your shares",
    items=("X-AT-029", "X-DIV-01"), example={"symbols": ["INFY"], "index": "NIFTY50"},
    private=True, slow=True, feature="rating_or_target",
)  # fmt: skip
def closing_review(ctx: Context, given: ReviewInput) -> Answer:
    day = reading_day(ctx, given.on)
    missing: list[Missing] = []
    if given.on and day != given.on and _trades(ctx, given.on):
        missing.append(Missing("Prices of the day", "they are not final yet", day))
    lines, state = Lines(), {}
    ctx.progress("Reading the indices")
    _day_of(ctx, lines, day, missing)
    ctx.progress("Counting the shares that rose")
    state["width"] = _width(ctx, lines, given.index, day, missing)
    state["leader"], ranks = _sectors(ctx, lines, day, missing)
    state["buyers"] = _funds(ctx, lines, day, missing)
    regime = _regime(ctx, day + timedelta(1), given.index, day)
    _state(lines, regime, day, missing)
    state |= _regime_state(regime)
    names, whose = _shares(ctx, given.symbols)
    ctx.progress("Reading the news of the day")
    news = _news(ctx, names, 2, given.on, missing)
    heavy = _weighed(ctx, news.named, names, day)
    nexts = _after(ctx, day)
    until = nexts[0] if nexts else day + timedelta(1)
    dated = _dates(ctx, names, day + timedelta(1), (until - day).days + 2, given.on, missing)
    released = _releases(ctx, day + timedelta(1), until, _midnight_after(day))
    before = last_look(ctx, CLOSING, day)
    moved = changed(CLOSING_STATES, state, before["state"] if before else None)
    text, sources, kept = lines.written()
    return Answer(
        headline=_opening(moved, before),
        facts=[Fact(label="States that changed", value=len(moved)),
               *_counted(names, missing, NEWS,
                         Fact(label="Events on your shares", value=len(news.named))),
               *_counted(names, missing, DATES,
                         Fact(label="Dates until the next trading day",
                              value=len(dated) + len(released))),
               Fact(label="Sources without new data", value=len(missing))],
        tables=[Table(title="What changed", columns=["State", "Before", "Now"], rows=moved),
                text, ranks, reports(heavy[:MOST_NEWS], "News on your shares"),
                apart(news.others, MOST_NEWS),
                _events(dated, released, day), gaps(missing), sources],
        notes=[*behind(ctx, given.on, day), *whose, BY_RULE,
               "No model wrote this. Every figure points to its saved value.",
               *(["This ran after its time, so it is late."] if given.late else [])],
        status="partial" if missing else "ok", reason_code="part_missing" if missing else "",
        as_of=day, output_class="security_opinion",
        data={"day": day, "state": state, "changed": moved, **kept,
              "missing": [m._asdict() for m in missing], "late": given.late},
    )  # fmt: skip


def _after(ctx: Context, day: date) -> list[date]:
    try:
        return [d for d in ctx.data.trading_days(day, day + timedelta(12)) if d > day]
    except DataGap:
        return []


def _day_of(ctx: Context, lines: Lines, day: date, missing: list[Missing]) -> None:
    for name in ("NIFTY50", "NIFTYBANK", "INDIAVIX"):
        title = INDICES.get(name, "India VIX")
        try:
            bars = ctx.data.bars(name, day - timedelta(14), day, known_on=day)
        except DataGap as gap:
            missing.append(Missing.of(title, gap))
            continue
        rows, source = bars.rows, bars.source.provider
        if len(rows) < 2 or rows[-1].day != day:
            last = rows[-1].day if rows else None
            missing.append(Missing(title, f"{source} has nothing for the day", last))
            continue
        move = 100 * (rows[-1].close / rows[-2].close - 1)
        lines.add("Indices", f"{title}: closing level {{}}, a move of {{}}.",
                  known(title, "level", rows[-1].close, "", day, source),
                  known(title, "move", move, "%", day, source))  # fmt: skip


def _width(ctx: Context, lines: Lines, index: str, day: date, missing: list[Missing]) -> str | None:
    try:
        held = universe(ctx, index, day, 2)
    except (DataGap, CannotDo) as gap:
        missing.append(Missing.of("Prices of the members", gap))
        return None
    if len(held.closes) < 2 or held.priced.iloc[-1] < 0.8 or held.priced.iloc[0] < 0.8:
        missing.append(Missing("Prices of the members", "fewer than 80% of them have a price"))
        return None
    now = held.member.iloc[-1]
    moved = (held.closes.iloc[-1] - held.closes.iloc[-2])[now]
    up, down = int((moved > 0).sum()), int((moved < 0).sum())
    who = INDICES.get(index, index)
    lines.add("Breadth", f"{who}: gainers {{}}, losers {{}}.",
              known(who, "gainers", up, "", day, "prices of the members"),
              known(who, "losers", down, "", day, "prices of the members"))  # fmt: skip
    share = up / max(1, up + down)
    return "most" if share >= 0.6 else "few" if share <= 0.4 else "about half"


def _sectors(ctx: Context, lines: Lines, day: date, missing: list[Missing]):
    from finbuzz.services.sectors.rotation import SECTORS, closes_of

    empty = Table(title="Sectors of the day", columns=["Sector", "Move"], units=["", "%"], rows=[])
    held = {n: c for n, c in closes_of(ctx, SECTORS, day).items() if len(c) > 1}
    moves = {n: 100 * (c.iloc[-1] / c.iloc[-2] - 1) for n, c in held.items()}
    if len(moves) < 2:
        missing.append(Missing("Sector indices", "fewer than two have a price for the day"))
        return None, empty
    order = sorted(moves, key=lambda n: -moves[n])
    for word, name in (("best", order[0]), ("weakest", order[-1])):
        lines.add("Sectors", f"{INDICES[name]}, the {word} sector: a move of {{}}.",
                  known(INDICES[name], "sector move", moves[name], "%", day,
                        "index prices"))  # fmt: skip
    if without := [INDICES[n] for n in SECTORS if n not in moves]:
        missing.append(Missing("Sector indices", f"no price for {', '.join(without)}"))
    return INDICES[order[0]], empty.model_copy(
        update={"rows": [[INDICES[n], round(moves[n], 2)] for n in order]}
    )


def _funds(ctx: Context, lines: Lines, day: date, missing: list[Missing]) -> str | None:
    try:
        held = ctx.call("sectors.flows", on=day).data
    except (DataGap, CannotDo) as gap:
        missing.append(Missing.of("Fund flows", gap))
        return None
    names = {"fii": "Foreign funds", "dii": "Indian institutions"}
    days = {w: date.fromisoformat(str(on)) for w, on in held["days"].items()}
    # The depository reports a day later than the exchange. Its own day is then named.
    final = held["final"] and day - NEW_ENOUGH <= days["fii"] <= day
    old = {w: on for w, on in days.items() if on != day and not (final and w == "fii")}
    if set(days.values()) != {day}:
        # Old figures are left out, or name their own day, so that day does not date the brief.
        ctx.set_aside()
    if len(old) == len(days) and len(set(old.values())) == 1:
        missing.append(Missing("Fund flows", "its figures end earlier", min(old.values())))
        return None
    for who, on in old.items():
        missing.append(Missing(f"Fund flows, {names[who].lower()}",
                               "its figures end earlier", on))  # fmt: skip
    fresh = {w: flow for w, flow in held["flows"].items() if w not in old}
    for who, flow in fresh.items():
        by_nsdl = final and who == "fii"
        when = f" in NSDL's report of {say_day(days[who])}" if by_nsdl else ""
        lines.add("Funds", f"{names[who]}: net buying of {{}}{when}.",
                  known(names[who], "net buying", flow["last"], "crore", days[who],
                        "NSDL" if by_nsdl else "saved NSE file", currency="INR"))  # fmt: skip
    first = fresh.get("fii")
    return None if first is None else "buying" if first["last"] > 0 else "selling"


def _weighed(
    ctx: Context, news: list[Story], names: list[str], day: date
) -> list[tuple[Story, float | None, Weight | None]]:
    if not news:
        return []
    try:
        rows = weighed(ctx, news, names, day, "single event")
    except DataGap:
        return [(s, None, None) for s in news]
    return sorted(rows, key=lambda r: -(r[2].score if r[2] else 0))
