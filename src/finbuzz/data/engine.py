"""The data engine: answers from the market tables and asks the fetch program for what is missing.

Every answer names its source. When no source can answer, `DataGap` says what each one replied.
"""

from __future__ import annotations

from collections.abc import Iterable
from contextlib import suppress
from datetime import UTC, date, datetime, time, timedelta
from uuid import UUID

from finbuzz.core.contracts import SourceRef
from finbuzz.core.db import Database
from finbuzz.data import calendar, names, reading, real_prices, rulebook, switches
from finbuzz.data.asking import FIRST_WAIT, Desk, Reply, Want, as_gap
from finbuzz.data.contracts import (
    Action,
    Bar,
    Bars,
    Chain,
    Contract,
    Data,
    DataGap,
    Figure,
    Instrument,
    Listed,
    Market,
    NewsItem,
    Rule,
    Slots,
)  # fmt: skip
from finbuzz.data.dates import Dates
from finbuzz.data.derive import derived
from finbuzz.data.found import Problem
from finbuzz.data.fund_values import CHECK_WAIT, FundValues
from finbuzz.data.order import (
    CLOSES,
    COMES,
    COMPANY_FEEDS,
    FIGURES,
    INDIA,
    NEWS_FEEDS,
    PRICES,
    SAVED,
    SPLITS_FROM,
    Path,
    months,
    series,
    settled,
)  # fmt: skip
from finbuzz.data.price_book import PriceBook, Seen, together
from finbuzz.data.registry import ref, sources
from finbuzz.data.renames import Renames, Span
from finbuzz.data.symbols import clean

FIRST_ACTION_DAY = date(2000, 1, 1)
SERIES_YEARS = 10
NEWS_EVERY = timedelta(minutes=30)
FIGURES_EVERY = timedelta(days=1)
MINUTES_EVERY = timedelta(minutes=2)
MINUTES_FROM = "yahoo"
"""The only free source of five-minute prices for both markets."""
CURRENCY = {"IN": "INR", "US": "USD"}
MOST_NEWS_SYMBOLS = 25
MOST_WEB_PAGES = 8
NOT_ASKED = Reply(False)


class NoData:
    """Says plainly that nothing is there."""

    def __getattr__(self, name: str):
        def ask(*_: object, **__: object):
            raise DataGap("no_source", "no data source is set up yet")

        return ask


class Engine:
    def __init__(
        self, db: Database, *, for_models: Iterable[str] = (), chosen: Iterable[str] = (),
        wait: float = FIRST_WAIT,
    ) -> None:  # fmt: skip
        """`for_models`: sources the user lets go to a hosted model, at their own risk.
        `chosen`: sources that are off until the user switches them on."""
        self._db, self._for_models = db, frozenset(for_models)
        self._desk = Desk(db, chosen, wait)
        self._prices = PriceBook(db, self._desk, self._ref)
        self._names = names.Names(db, self._desk, self._ref)
        self._funds = FundValues(db, self._desk, self._ref, self._prices.lacks,
                                 min(wait, CHECK_WAIT))  # fmt: skip

    def _ref(self, source: str, dataset: str, at: datetime, digest: str = "") -> SourceRef:
        return ref(source, dataset, at, digest, ai_allowed=source in self._for_models)

    # Names

    def find(self, text: str, market: Market | None = None) -> list[Instrument]:
        return self._names.find(text, market)

    def find_here(self, text: str, market: Market | None = None) -> list[Instrument]:
        return self._names.find_here(text, market)

    def known(self, symbols: list[str], *, market: Market = "IN") -> set[str]:
        asked = {}
        for symbol in symbols:
            with suppress(Problem):
                asked[symbol] = clean(symbol)
        if market == "IN":
            with self._db.shared() as conn:
                renames, today = Renames(conn, list(asked.values())), date.today()
            for symbol, ours in asked.items():
                with suppress(DataGap):  # Two companies had it. As it is written it may be known.
                    asked[symbol] = renames.today(ours, today)[0]
        found = self._names.known(set(asked.values()), market)
        return {s for s, ours in asked.items() if ours in found}

    def instrument(self, symbol: str, market: Market = "IN") -> Instrument:
        ours = self._symbol(symbol, market)
        try:
            return self._names.one(ours, market)
        except DataGap:
            new = self._names.renamed([ours]) if market == "IN" else {}
            if ours not in new:
                raise
        return self._names.one(new[ours], market)

    def members(self, index: str, on: date | None = None) -> list[Instrument]:
        return self._names.members(self._symbol(index, "IN"), on or date.today())

    def _symbol(self, symbol: str, market: str, on: date | None = None) -> str:
        """The name of today for the share that was called so on that day."""
        try:
            made = clean(symbol)
        except Problem as problem:
            raise DataGap("not_found", problem.reason) from None
        if market != "IN":
            return made
        with self._db.shared() as conn:
            return Renames(conn, [made]).today(made, on or date.today())[0]

    def _spans(self, symbol: str, market: str) -> list[Span]:
        """The exchange's files hold a share under the name of each day."""
        if market != "IN":
            return [Span(symbol, None, None)]
        with self._db.shared() as conn:
            return Renames(conn, [symbol]).spans(symbol)

    # Prices

    def bars(
        self, symbol: str, start: date, end: date | None = None, *, market: Market = "IN",
        adjusted: bool = True, known_on: date | None = None,
    ) -> Bars:  # fmt: skip
        found, gaps = self.many_bars(
            [symbol], start, end, market=market, adjusted=adjusted, known_on=known_on
        )
        for gap in gaps.values():
            raise gap
        return found[symbol]

    def many_bars(
        self, symbols: list[str], start: date, end: date | None = None, *, market: Market = "IN",
        adjusted: bool = True, known_on: date | None = None,
    ) -> tuple[dict[str, Bars], dict[str, DataGap]]:  # fmt: skip
        """The answers carry the names that were asked for, also when a share was renamed since."""
        today = date.today()
        seen = min(known_on or today, today)
        span = Seen(start, min(end or seen, seen), known_on, today)
        if span.start > span.end:
            gap = DataGap("no_prices", f"there are no prices from {start:%d %b %Y} on")
            return {}, dict.fromkeys(symbols, gap)
        named, changed, gaps = self._named(symbols, market, seen)
        found, missing = self._prices.get(list(set(named.values())), span, market, adjusted)
        if market == "IN" and (new := self._names.renamed(missing)):
            # An old name: the same question again under the new one.
            named = {s: new.get(ours, ours) for s, ours in named.items()}
            changed |= {ours: f"{ours} is now called {now}." for ours, now in new.items()}
            more, still = self._prices.get(list(set(new.values())), span, market, adjusted)
            found, missing = found | more, missing | still
        gaps |= {s: missing[ours] for s, ours in named.items() if ours in missing}
        made = {}
        for symbol, ours in named.items():
            if ours in found:
                bars, told = found[ours], changed.get(symbol) or changed.get(symbol.upper())
                made[symbol] = (
                    bars.model_copy(update={"notes": (told, *bars.notes)}) if told else bars
                )
        return made, gaps

    def _named(
        self, symbols: list[str], market: Market, on: date
    ) -> tuple[dict[str, str], dict[str, str], dict[str, DataGap]]:
        """What each is called today, a sentence for each that changed, and what is no symbol."""
        named: dict[str, str] = {}
        changed: dict[str, str] = {}
        gaps: dict[str, DataGap] = {}
        for symbol in symbols:
            try:
                named[symbol] = clean_or_gap(symbol)
            except DataGap as gap:
                gaps[symbol] = gap
        if market == "IN":
            with self._db.shared() as conn:
                renames = Renames(conn, named.values())
            for symbol, ours in list(named.items()):
                try:
                    named[symbol], since = renames.today(ours, on)
                except DataGap as gap:
                    gaps[symbol] = gap
                    del named[symbol]
                    continue
                if since:
                    changed[symbol] = f"{ours} is called {named[symbol]} since {since:%d %b %Y}."
        return named, changed, gaps

    def minutes(self, symbol: str, start: date, *, market: Market = "IN") -> Slots:
        if market not in CURRENCY:
            raise DataGap("no_source", "five-minute prices are known for India and the US only")
        ours, now = self._symbol(symbol, market), datetime.now(UTC)
        _, final = settled(market, date.today(), now)
        here = now.astimezone(CLOSES[market][1])
        # After the close nothing new comes. During the day an answer is old after two minutes.
        open_now = here.weekday() < 5 and here.date() > final.astimezone(here.tzinfo).date()
        since = now - MINUTES_EVERY if open_now else final
        reply = self._desk.one(Want(MINUTES_FROM, "minutes", market, ours), since)
        if not reply.ok:
            raise as_gap(f"there are no five-minute prices of {ours}", {MINUTES_FROM: reply})
        with self._db.shared() as conn:
            rows = reading.slots(conn, MINUTES_FROM, market, ours, start, str(here.tzinfo))
        if not rows:
            raise DataGap("too_old", f"there are no five-minute prices of {ours} from "
                          f"{start:%d %b %Y} on")  # fmt: skip
        return Slots(
            symbol=ours, market=market, currency=CURRENCY[market], rows=tuple(rows),
            source=self._ref(MINUTES_FROM, f"minutes:{market}:{ours}", reply.at, reply.digest),
        )  # fmt: skip

    def by_source(
        self, symbol: str, start: date, end: date | None = None, *, market: Market = "IN"
    ) -> tuple[dict[str, Bars], dict[str, DataGap]]:
        """The prices of one share as each source gives them, not corrected for splits."""
        ours, today = self._symbol(symbol, market), date.today()
        span = Seen(start, min(end or today, today), None, today)
        found: dict[str, Bars] = {}
        gaps: dict[str, DataGap] = {}
        for source in PRICES[market]:
            held, missing = self._prices.get([ours], span, market, False, source)
            if ours in held:
                found[source] = held[ours]
            else:
                gaps[source] = missing[ours]
        return found, gaps

    def actions(
        self, symbol: str, *, market: Market = "IN", known_on: date | None = None
    ) -> Listed:
        today = date.today()
        seen = min(known_on or today, today)
        ours = self._symbol(symbol, market, seen)
        # They come with the prices. The prices themselves may be missing for a past day.
        _, gaps = self.many_bars([ours], FIRST_ACTION_DAY, market=market)
        with self._db.shared() as conn:
            real = real_prices.look(conn, [ours] if market == "IN" else [], FIRST_ACTION_DAY)
            rows = (real[ours].actions(seen) if real
                    else reading.actions(conn, market, [ours], seen).get(ours, []))  # fmt: skip
            told = reading.covered(conn, SPLITS_FROM, "prices", market, [ours]).get(ours)
            lists_ = reading.packets(conn, seen) if market == "IN" and told is None else None
        unpaid = real[ours].missing(seen) if real else []
        if told is None and not rows and not (real and lists_):
            raise gaps.get(ours) or DataGap(
                "no_actions", f"no source could say which splits and dividends {symbol} had"
            )
        about = {r["note"] if ours in r["note"] else f"{ours}: {r['note']}": r["ex_day"]
                 for r in rows if r["note"]}  # fmt: skip
        if real:
            about |= {n.text: n.day for n in real[ours].decided.notes if n.day <= seen}
        notes = [*about, *unpaid]
        if told is None:
            said = f"Only the exchange's lists name splits and dividends of {ours}"
            if lists_:
                said += f", and they are here from {lists_.first:%d %b %Y} on"
                about[f"{said}. Older ones may be missing."] = lists_.first
            notes.append(f"{said}. Older ones may be missing.")
        elif told.up_to < min(seen, settled(market, today, datetime.now(UTC))[0]):
            notes.append(f"Splits and dividends of {ours} are known up to {told.up_to:%d %b %Y}.")
        both = [self._ref(s, f"actions:{ours}", at) for s, at in real[ours].at.items()
                ] if real and notes else []  # fmt: skip
        return Listed([self._action(ours, r) for r in rows], dict.fromkeys(notes), about,
                      together(both) if both else None)  # fmt: skip

    def _action(self, symbol: str, r: dict) -> Action:
        """When its note quotes other sources, their rights count too."""
        refs = [self._ref(a["source"], f"actions:{symbol}", a["received_at"])
                for a in (r, *r["others"])]  # fmt: skip
        return Action(kind=r["kind"], ex_day=r["ex_day"], value=r["value"], note=r["note"],
                      source=together(refs))  # fmt: skip

    def nav(
        self, scheme: str, start: date, end: date | None = None, *, known_on: date | None = None
    ) -> Bars:
        """A value is published the evening of its day, so it is known on that day."""
        today = date.today()
        seen = min(known_on or today, today)
        last = min(end or seen, seen)
        return self._funds.bars(scheme.strip(), start, last, known_on)

    # Figures

    def figures(
        self, symbol: str, names: list[str] | None = None, *, market: Market = "IN",
        known_on: date | None = None,
    ) -> list[Figure]:  # fmt: skip
        """Each figure from the first source that has it. No line mixes two sources."""
        today = date.today()
        seen = min(known_on or today, today)
        ours = self._symbol(symbol, market, seen)
        found: dict[str, list[Figure]] = {}
        failed: dict[str, Reply | str] = {}
        for source in FIGURES.get(market, ()):
            reply = NOT_ASKED
            if source not in SAVED:
                want = Want(source, "figures", market, ours)
                reply = self._desk.one(want, datetime.now(UTC) - FIGURES_EVERY)
            if not reply.ok:
                failed[source] = reply if source not in SAVED else "not in its files"
            rows = self._figure_rows(source, market, ours, seen, reply)
            at = reply.at if reply.ok else None
            for row in rows + derived(rows):
                name = row["name"]
                other = name in found and found[name][0].source.provider != source
                if other or (names is not None and name not in names):
                    continue
                figure = self._figure(source, ours, row, at, reply.digest)
                found.setdefault(name, []).append(figure)
            enough = source not in SAVED if names is None else set(names) <= found.keys()
            if found and enough:
                break
        if not found:
            raise as_gap(f"there are no such figures of {symbol} for that day", failed)
        flat = [f for figures in found.values() for f in figures]
        return sorted(flat, key=lambda f: (f.period_end, f.name))

    def _figure_rows(
        self, source: str, market: str, subject: str, seen: date, reply: Reply
    ) -> list[dict]:
        if reply.found is not None:
            return _latest(reply, seen)
        spans = [Span(subject, None, None)]
        if source in SAVED and market:
            spans = self._spans(subject, market)
        with self._db.shared() as conn:
            return [
                row for n in reversed(spans)
                for row in reading.figures(conn, source, market, n.name, seen)
                if n.holds(row["period_end"])
            ]  # fmt: skip

    def _figure(
        self, source: str, subject: str, row: dict, at: datetime | None, digest: str
    ) -> Figure:
        received = at or row["received_at"]
        return Figure(
            **{k: v for k, v in row.items() if k != "received_at"},
            source=self._ref(source, f"figures:{subject}", received, digest),
        )

    def series(self, name: str, *, known_on: date | None = None) -> Listed:
        name, today = name.strip().lower(), date.today()
        seen = min(known_on or today, today)
        if name in RULE_SERIES:
            return _from_rules(name, seen)
        path = series().get(name)
        if path is None:
            return self._saved_series(name, seen)
        if path.by_month:
            return self._by_month(path, name, seen)
        market, start = "", date(max(seen.year - SERIES_YEARS, 1990), 1, 1)
        with self._db.shared() as conn:
            asked = reading.covered(conn, path.source, path.dataset, market, [path.key])
        if path.key in asked and asked[path.key].first <= start:
            # Older years do not change, so only those since the last answer are asked for again.
            last = min(asked[path.key].up_to, today - timedelta(31))
            start = date(last.year, 1, 1)
        reply = self._desk.one(
            Want(path.source, path.dataset, market, path.key, start), datetime.now(UTC) - path.every
        )
        rows = self._figure_rows(path.source, market, name, seen, reply)
        if not rows:
            failed = {path.source: reply if not reply.ok else "nothing for that day"}
            raise as_gap(f"there is no {name} for that day", failed)
        at = reply.at if reply.ok else None
        notes = () if reply.ok else (
            f"{sources()[path.source].title} does not answer now ({reply.reason}); these values "
            "were received before.",
        )  # fmt: skip
        return Listed((self._figure(path.source, name, r, at, reply.digest) for r in rows), notes)

    def _by_month(self, path: Path, name: str, seen: date) -> Listed:
        """What came of the months asked for, and which of them did not."""
        today, recent = date.today(), datetime.now(UTC) - path.every
        asked = {Want(path.source, path.dataset): recent}
        for month, final in months(today).items():
            closed = final and datetime.combine(min(final, today), time(), UTC)
            asked[Want(path.source, path.dataset, "", month)] = closed or recent
        replies = self._desk.get(asked)
        lost = {w: r for w, r in replies.items() if not r.ok}
        with self._db.shared() as conn:
            rows = reading.figures(conn, path.source, "", name, seen)
        if not rows:
            failed = {path.source: next(iter(lost.values()), "nothing for that day")}
            raise as_gap(f"there is no {name} for that day", failed)
        title = sources()[path.source].title
        notes = [f"{title} did not answer for {w.key or 'the newest day'} ({r.reason}), so days "
                 "may be missing." for w, r in lost.items()]  # fmt: skip
        return Listed((self._figure(path.source, name, r, None, "") for r in rows), notes)

    def _saved_series(self, name: str, seen: date) -> Listed:
        with self._db.shared() as conn:
            for source in sorted(SAVED):
                if rows := reading.figures(conn, source, "", name, seen):
                    return Listed(self._figure(source, name, r, None, "") for r in rows)
        raise DataGap(
            "no_series",
            f"there is no series called {name[:60]} for that day. A list of your own can be saved "
            f"as var/import/series/{name[:60]}.csv",
        )

    # News and dates

    def news(
        self, symbols: list[str] | None = None, *, days: int = 7, known_on: date | None = None
    ) -> list[NewsItem]:
        """Only what was collected. News of a time before that is a gap, not an empty list."""
        today = date.today()
        seen = min(known_on or today, today)
        ours = None if symbols is None else [clean_or_gap(s) for s in symbols]
        if ours is None:
            wants = [
                Want(s, "news", "", feed) for s, feed in NEWS_FEEDS
                if not sources()[s].ask_first or s in self._desk.chosen
            ]  # fmt: skip
        else:
            homes, first = self._homes(ours), ours[:MOST_NEWS_SYMBOLS]
            wants = [Want("yahoo", "news", homes[s], s) for s in first]
            wants += [Want("google_news", "news", "IN", s) for s in first if homes[s] == "IN"]
            if "IN" in homes.values():
                wants += [Want(s, "news", "", feed) for s, feed in COMPANY_FEEDS]
        since = datetime.now(UTC) - NEWS_EVERY
        replies = self._desk.get(dict.fromkeys(wants, since)) if seen == today else {}
        asked = sorted({w.source for w in wants} | SAVED)
        with self._db.shared() as conn:
            rows = reading.news(conn, asked, ours, seen - timedelta(days), seen)
            begun = [
                held.since.astimezone(INDIA).date() for w in wants for held in
                reading.covered(conn, w.source, w.dataset, w.market, [w.key]).values()
            ]  # fmt: skip
            oldest = min(begun, default=None)
        if not rows and seen == today and not any(r.ok for r in replies.values()):
            raise as_gap("there is no news", {w.source: r for w, r in replies.items()})
        if not rows and (oldest is None or oldest > seen):
            raise DataGap("news_not_kept", f"no news of {seen:%d %b %Y} was collected")
        return [self._item(r["source"], r) for r in rows]

    def _homes(self, symbols: list[str]) -> dict[str, str]:
        """A share that we know only from the US belongs there. The others are Indian."""
        with self._db.shared() as conn:
            rows = conn.execute(
                "SELECT symbol, array_agg(market) AS markets FROM market.instruments "
                "WHERE symbol = ANY(%s) GROUP BY symbol",
                (symbols,),
            ).fetchall()
        known = {r["symbol"]: r["markets"] for r in rows}
        return {s: "US" if "IN" not in known.get(s, ["IN"]) else "IN" for s in symbols}

    def _item(self, source: str, r: dict) -> NewsItem:
        return NewsItem(
            id=r["id"], title=r["title"], text=r["text"], link=r["link"], kind=r["kind"],
            published_at=r["published_at"], timed=r["timed"], publisher=r["publisher"],
            symbols=tuple(r["symbols"]),
            source=self._ref(source, "news", r["received_at"]),
        )  # fmt: skip

    def search(self, text: str, *, days: int = 30) -> list[NewsItem]:
        want = Want("tavily", "search", "", " ".join(text.split())[:200],
                    date.today() - timedelta(days))  # fmt: skip
        reply = self._desk.one(want, datetime.now(UTC) - NEWS_EVERY)
        if not reply.ok or reply.found is None:
            raise as_gap("the web could not be searched", {"tavily": reply})
        items = [{**n.model_dump(), "received_at": reply.at} for n in reply.found.news]
        return [self._item("tavily", n) for n in items[:MOST_WEB_PAGES]]

    def events(
        self, start: date, end: date, *, symbols: list[str] | None = None, market: Market = "IN",
        known_on: date | None = None, as_far: bool = False,
    ) -> Listed:  # fmt: skip
        return Dates(self._db, self._desk, self._ref, self.actions).events(
            start, end, None if symbols is None else [clean_or_gap(s) for s in symbols], market,
            known_on, as_far,
        )  # fmt: skip

    def trading_days(self, start: date, end: date, *, market: Market = "IN") -> Listed:
        return calendar.trading_days(self._db, self.many_bars, start, end, market)

    # Futures, options, rules

    def chain(self, symbol: str, day: date | None = None, *, known_on: date | None = None) -> Chain:
        today = date.today()
        seen = min(known_on or today, today)
        ours = self._symbol(symbol, "IN", seen)
        name = next((n.name for n in self._spans(ours, "IN") if n.holds(day or seen)), ours)
        with self._db.shared() as conn:
            rows = reading.chain(conn, name, day, seen)
            if not rows:
                raise DataGap(
                    "no_chain",
                    f"there are no futures and options of {ours} for that day. {COMES}. Of futures "
                    "and options it fetches the last ten trading days",
                )
            source, on = rows[0]["source"], rows[0]["day"]
            spot = next((r["spot"] for r in rows if r["spot"]), None)
            if spot is None:
                closed = reading.prices(conn, source, "IN", [name], on, on, None)
                spot = closed[name][0].close if name in closed else None
        parts = set(Contract.model_fields)
        return Chain(
            symbol=ours, day=on, spot=spot,
            source=self._ref(source, f"chain:{ours}", max(r["received_at"] for r in rows)),
            contracts=tuple(
                Contract(**{k: v for k, v in r.items() if k in parts and k != "strike"},
                         strike=r["strike"] or None)
                for r in rows
            ),
        )  # fmt: skip

    def rule(self, name: str, on: date | None = None) -> Rule:
        return rulebook.value(name, on)


# Series that are rules: a rate that holds until it is changed.
RULE_SERIES = {"in.repo_rate": "rates.repo"}


def _from_rules(name: str, seen: date) -> Listed:
    """One point for each change."""
    held = [r for r in rulebook.history(RULE_SERIES[name]) if r.start and r.start <= seen]
    found = [
        Figure(
            name=name, period="point", period_end=r.start, value=float(r.value), unit="%",
            known_on=r.start, source=r.source,
        )
        for r in held
    ]  # fmt: skip
    if not found:
        raise DataGap("no_series", f"the rule book has no {name} for that day")
    unsure = [f"{r.start:%d %b %Y}" for r in held if not r.verified]
    notes = [f"Not yet compared with the official page: {', '.join(unsure)}."] if unsure else ()
    return Listed(found, notes)


def _latest(reply: Reply, seen: date) -> list[dict]:
    """The same choice as in `reading.figures`, for a reply that is not stored."""
    held: dict[tuple, dict] = {}
    for f in sorted(reply.found.figures, key=lambda f: f.known_on):
        if f.known_on <= seen:
            row = f.model_dump(exclude={"market", "subject", "guessed"})
            held[f.name, f.period, f.period_end] = {
                **row, "known_on_guessed": f.guessed, "received_at": reply.at,
            }  # fmt: skip
    return list(held.values())


def clean_or_gap(symbol: str) -> str:
    try:
        return clean(symbol)
    except Problem as problem:
        raise DataGap("not_found", problem.reason) from None


def open_data(db: Database, tenant_id: UUID) -> Data:
    """With the user's own switches: `ai_process:<source>` and `use:<source>`."""
    with db.space(tenant_id) as conn:
        for_models, chosen = (switches.turned_on(conn, s) for s in ("ai_process", "use"))
        return Engine(db, for_models=for_models, chosen=chosen)


__all__ = ["Bar", "Engine", "NoData", "open_data"]
