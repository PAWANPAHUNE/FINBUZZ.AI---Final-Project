"""Made-up market data that obeys the real rules of `Data`. For tests only.

    fake = FakeData(today=date(2025, 6, 30))
    fake.share("UPCO", start=date(2024, 1, 1), days=300, price=100, trend=0.2, wiggle=1)
    fake.split("UPCO", date(2024, 9, 2), 2)
    fake.dividend("UPCO", date(2024, 7, 1), 3)
    fake.share("GONE", closes=[50, 40, 20], start=date(2024, 1, 1), delisted_on=date(2024, 1, 3))
    fake.figure("UPCO", "revenue", date(2024, 3, 31), 5e9, known_on=date(2024, 5, 20))
    fake.point("in.cpi_yoy", date(2024, 3, 31), 4.85, known_on=date(2024, 4, 12))
    fake.index("NIFTY50", ["UPCO"], since=date(2024, 1, 1))
    run_capability(db, founder, "...", {...}, data=fake)

Prices you give are the real ones of that day (`closes`) or a smooth path that `split` breaks, as
on an exchange. Same input, same data, every time. Anything you did not add raises `DataGap`.
"""

from __future__ import annotations

import math
import random
from datetime import UTC, date, datetime, time, timedelta

from finbuzz.core.contracts import Rights, SourceRef
from finbuzz.data import rulebook
from finbuzz.data.adjust import adjust
from finbuzz.data.contracts import (
    Action,
    Bar,
    Bars,
    Chain,
    Contract,
    DataGap,
    Event,
    Figure,
    Instrument,
    Kind,
    Listed,
    Market,
    NewsItem,
    Rule,
    Slot,
    Slots,
)  # fmt: skip

ALL_RIGHTS = Rights(
    store=True, display_owner=True, display_others=True, ai_process=True, derive=True,
    redistribute=True, paper_trading=True, mcp_deliver=True, external_ai=True,
)  # fmt: skip
# What a source such as Yahoo allows: use it here, but no hosted model may see it.
LOCAL_ONLY = Rights(store=True, display_owner=True, derive=True)
CURRENCY = {"IN": "INR", "US": "USD", "CRYPTO": "USD", "FX": "INR", "GLOBAL": "USD"}


def weekdays(start: date, count: int) -> list[date]:
    """The next `count` weekdays from `start`, itself included."""
    days = [start + timedelta(n) for n in range(count * 7 // 5 + 7)]
    return [d for d in days if d.weekday() < 5][:count]


class FakeData:
    def __init__(self, *, today: date | None = None, rights: Rights = ALL_RIGHTS) -> None:
        self.today = today or date.today()
        self.rights = rights
        self._instruments: dict[tuple[Market, str], Instrument] = {}
        self._rows: dict[tuple[Market, str], list[Bar]] = {}
        self._actions: dict[tuple[Market, str], list[Action]] = {}
        self._figures: list[tuple[Market, str, Figure]] = []
        self._points: dict[str, list[Figure]] = {}
        self._navs: dict[str, list[Bar]] = {}
        self._members: dict[str, list[tuple[str, date, date | None]]] = {}
        self._news: list[NewsItem] | None = None
        self._events: list[tuple[Market, Event]] | None = None
        self._holidays: set[date] = set()
        self._chains: dict[tuple[str, date], Chain] = {}
        self._rules: dict[str, list[Rule]] = {}
        self._renamed: dict[tuple[Market, str], str] = {}
        self.second: dict[str, Bars] = {}
        self._slots: dict[tuple[Market, str], list[Slot]] = {}

    def ref(self, dataset: str) -> SourceRef:
        return SourceRef(
            provider="synthetic", dataset=dataset, licence_id="synthetic", rights=self.rights,
            retrieved_at=datetime.combine(self.today, time(), UTC), hash=f"synthetic:{dataset}",
        )  # fmt: skip

    # Making the data

    def share(
        self, symbol: str, *, start: date = date(2024, 1, 1), days: int = 250,
        price: float = 100.0, trend: float = 0.0, wiggle: float = 0.0, seed: int = 1,
        closes: list[float] | None = None, volume: float = 1_000_000, market: Market = "IN",
        kind: Kind = "share", name: str = "", sector: str = "", industry: str = "",
        isin: str = "", lot_size: int = 1, delisted_on: date | None = None,
    ) -> Instrument:  # fmt: skip
        """`trend` is percent each day, `wiggle` the usual random move in percent."""
        key = (market, symbol)
        if closes is None:
            closes = _path(price, trend, wiggle, days, seed)
        on = [d for d in weekdays(start, len(closes) + len(self._holidays))
              if d not in self._holidays][: len(closes)]  # fmt: skip
        self._rows[key] = _bars(on, closes, volume, wiggle)
        if delisted_on:
            self._rows[key] = [r for r in self._rows[key] if r.day <= delisted_on]
        self._actions.setdefault(key, [])
        self._instruments[key] = Instrument(
            symbol=symbol, market=market, kind=kind, name=name or f"{symbol} (made up)", isin=isin,
            sector=sector, industry=industry, currency=CURRENCY[market], lot_size=lot_size,
            listed_on=on[0], delisted_on=delisted_on, source=self.ref(f"instrument:{symbol}"),
        )  # fmt: skip
        return self._instruments[key]

    def bars_of(self, symbol: str, rows: list[Bar], market: Market = "IN") -> None:
        """Puts exact prices in place of the ones that were made, for planted faults."""
        if (market, symbol) not in self._instruments:
            self.share(symbol, start=rows[0].day, closes=[1.0], market=market)
        self._rows[market, symbol] = list(rows)

    def split(self, symbol: str, ex_day: date, factor: float, market: Market = "IN") -> None:
        self._share_out("split", symbol, ex_day, factor, market)

    def bonus(self, symbol: str, ex_day: date, factor: float, market: Market = "IN") -> None:
        """A 1:1 bonus has factor 2."""
        self._share_out("bonus", symbol, ex_day, factor, market)

    def renamed(self, old: str, new: str, market: Market = "IN") -> None:
        """The share `new` was called `old` before. Asked for by its old name it is found as well,
        and prices say so, as in the real engine."""
        self._renamed[market, old] = new

    def _share_out(self, kind, symbol: str, ex_day: date, factor: float, market: Market) -> None:
        """From that day on, the price falls and the volume rises by the factor."""
        key = (market, symbol)
        self._rows[key] = [
            r if r.day < ex_day else Bar(
                day=r.day, open=r.open / factor, high=r.high / factor, low=r.low / factor,
                close=r.close / factor, volume=r.volume * factor,
            )
            for r in self._rows[key]
        ]  # fmt: skip
        self._act(kind, symbol, ex_day, factor, market)

    def dividend(self, symbol: str, ex_day: date, money: float, market: Market = "IN") -> None:
        self._act("dividend", symbol, ex_day, money, market)

    def _act(self, kind, symbol: str, ex_day: date, value: float, market: Market) -> None:
        self._actions[market, symbol].append(
            Action(kind=kind, ex_day=ex_day, value=value, source=self.ref(f"actions:{symbol}"))
        )

    def figure(
        self, symbol: str, name: str, period_end: date, value: float, *, known_on: date,
        period: str = "year", unit: str = "INR", guessed: bool = False, market: Market = "IN",
    ) -> None:  # fmt: skip
        """Add the same period twice with two `known_on` days to model a correction."""
        made = self._figure(name, period_end, value, known_on, period, unit, guessed)
        self._figures.append((market, symbol, made))

    def point(
        self, series: str, period_end: date, value: float, *, known_on: date | None = None,
        period: str = "month", unit: str = "%",
    ) -> None:  # fmt: skip
        made = self._figure(series, period_end, value, known_on or period_end, period, unit, False)
        self._points.setdefault(series, []).append(made)

    def _figure(self, name, period_end, value, known_on, period, unit, guessed) -> Figure:
        return Figure(
            name=name, period_end=period_end, period=period, value=value, unit=unit,
            known_on=known_on, known_on_guessed=guessed, source=self.ref(f"figures:{name}"),
        )  # fmt: skip

    def fund(self, scheme: str, values: list[float], start: date = date(2024, 1, 1)) -> None:
        on = weekdays(start, len(values))
        self._navs[scheme] = [
            Bar(day=d, open=v, high=v, low=v, close=v, volume=0)
            for d, v in zip(on, values, strict=True)
        ]

    def index(
        self, index: str, symbols: list[str], *, since: date, until: date | None = None
    ) -> None:
        """Members from `since` up to and including `until`. Call again to add later ones."""
        self._members.setdefault(index, []).extend((s, since, until) for s in symbols)

    def headline(
        self, title: str, at: datetime, *symbols: str, text: str = "", kind: str = "news"
    ) -> None:
        self._news = self._news or []
        self._news.append(
            NewsItem(
                id=f"n{len(self._news)}", title=title, text=text, symbols=symbols, kind=kind,
                link=f"https://news.example/{len(self._news)}", source=self.ref("news"),
                published_at=at if at.tzinfo else at.replace(tzinfo=UTC),
            )
        )  # fmt: skip

    def event(
        self, kind: str, day: date, title: str = "", symbol: str = "", *,
        known_on: date | None = None, detail: str = "", market: Market = "IN",
    ) -> None:  # fmt: skip
        self._events = self._events or []
        made = Event(
            kind=kind, day=day, title=title or kind, symbol=symbol, detail=detail,
            known_on=known_on, source=self.ref("events"),
        )  # fmt: skip
        self._events.append((market, made))

    def holiday(self, *days: date) -> None:
        """Call it before `share`, so no price falls on that day."""
        self._holidays.update(days)

    def options(
        self, symbol: str, day: date, spot: float, expiry: date, strikes: list[float], *,
        lot_size: int = 75, iv: float = 0.15, oi: float = 100_000,
    ) -> None:  # fmt: skip
        """A future and a call and put at each strike, priced by Black-Scholes at one volatility."""
        years = max((expiry - day).days, 1) / 365
        lines = [_contract("future", expiry, None, spot, oi, lot_size)]
        for strike in strikes:
            call = _black_scholes(spot, strike, iv, years)
            lines.append(_contract("call", expiry, strike, call, oi, lot_size))
            lines.append(_contract("put", expiry, strike, call - spot + strike, oi, lot_size))
        held = self._chains.get((symbol, day))
        self._chains[symbol, day] = Chain(
            symbol=symbol, day=day, spot=spot, source=self.ref(f"chain:{symbol}"),
            contracts=(*(held.contracts if held else ()), *lines),
        )  # fmt: skip

    def set_rule(
        self, name: str, value, *, start: date | None = None, end: date | None = None,
        unit: str = "", verified: bool = True,
    ) -> None:  # fmt: skip
        """Hides the real rule of this name, so a test does not change when the law does."""
        self._rules.setdefault(name, []).append(
            Rule(
                name=name, value=value, unit=unit, start=start, end=end, verified=verified,
                link="https://rules.example/", note="made up", source=self.ref(f"rule:{name}"),
            )
        )  # fmt: skip

    # Answering, as `Data` does

    def _seen(self, known_on: date | None) -> date:
        return min(known_on or self.today, self.today)

    def find(self, text: str, market: Market | None = None) -> list[Instrument]:
        return self._look_up(text, market, "not_found")

    def find_here(self, text: str, market: Market | None = None) -> list[Instrument]:
        return self._look_up(text, market, "not_here")

    def known(self, symbols: list[str], *, market: Market = "IN") -> set[str]:
        now = {s: self._renamed.get((market, s), s) for s in symbols}
        return {s for s, new in now.items()
                if (market, new) in self._instruments or new in self._navs}  # fmt: skip

    def _look_up(self, text: str, market: Market | None, code: str) -> list[Instrument]:
        want = text.strip().lower()
        found = [
            i for i in self._instruments.values()
            if market in (None, i.market)
            and (want in i.symbol.lower() or want in i.name.lower() or want == i.isin.lower())
        ]  # fmt: skip
        if not found:
            raise DataGap(code, f"nothing is called {text}")
        return found

    def instrument(self, symbol: str, market: Market = "IN") -> Instrument:
        symbol = self._renamed.get((market, symbol), symbol)
        if (market, symbol) not in self._instruments:
            raise DataGap("not_found", f"{symbol} is not known in {market}")
        return self._instruments[market, symbol]

    def bars(
        self, symbol: str, start: date, end: date | None = None, *, market: Market = "IN",
        adjusted: bool = True, known_on: date | None = None,
    ) -> Bars:  # fmt: skip
        held, asked = self.instrument(symbol, market), symbol
        symbol = held.symbol
        seen = self._seen(known_on)
        last = min(end or seen, seen)
        rows = [r for r in self._rows[market, symbol] if start <= r.day <= last]
        if not rows:
            raise DataGap("no_prices", f"there are no prices of {symbol} for those days")
        if adjusted:
            splits = [(a.ex_day, a.value) for a in self._actions[market, symbol]
                      if a.kind in ("split", "bonus")]  # fmt: skip
            rows = adjust(rows, splits, seen)
        return Bars(
            symbol=symbol, market=market, currency=held.currency, adjusted=adjusted,
            rows=tuple(rows), source=self.ref(f"prices:{symbol}"),
            notes=() if asked == symbol else (f"{asked} is now called {symbol}.",),
        )  # fmt: skip

    def many_bars(
        self, symbols: list[str], start: date, end: date | None = None, *, market: Market = "IN",
        adjusted: bool = True, known_on: date | None = None,
    ) -> tuple[dict[str, Bars], dict[str, DataGap]]:  # fmt: skip
        found, gaps = {}, {}
        for symbol in symbols:
            try:
                found[symbol] = self.bars(
                    symbol, start, end, market=market, adjusted=adjusted, known_on=known_on
                )
            except DataGap as gap:
                gaps[symbol] = gap
        return found, gaps

    def slots_of(self, symbol: str, rows: list[Slot], market: Market = "IN") -> None:
        self._slots[market, symbol] = sorted(rows, key=lambda s: s.start)

    def minutes(self, symbol: str, start: date, *, market: Market = "IN") -> Slots:
        rows = tuple(s for s in self._slots.get((market, symbol), []) if s.start.date() >= start)
        if not rows:
            raise DataGap("not_found", f"there are no five-minute prices of {symbol}")
        return Slots(symbol=symbol, market=market, currency=CURRENCY[market], rows=rows,
                     source=self.ref(f"minutes:{symbol}"))  # fmt: skip

    def by_source(
        self, symbol: str, start: date, end: date | None = None, *, market: Market = "IN"
    ) -> tuple[dict[str, Bars], dict[str, DataGap]]:
        """`second` holds what another source says."""
        found = {"synthetic": self.bars(symbol, start, end, market=market, adjusted=False)}
        if symbol in self.second:
            found["second"] = self.second[symbol]
        return found, {"third": DataGap("no_key", "it needs a key")}

    def actions(
        self, symbol: str, *, market: Market = "IN", known_on: date | None = None
    ) -> Listed:
        symbol = self.instrument(symbol, market).symbol
        seen = self._seen(known_on)
        held = self._actions[market, symbol]
        return Listed(sorted((a for a in held if a.ex_day <= seen), key=lambda a: a.ex_day))

    def figures(
        self, symbol: str, names: list[str] | None = None, *, market: Market = "IN",
        known_on: date | None = None,
    ) -> list[Figure]:  # fmt: skip
        mine = [f for m, s, f in self._figures if (m, s) == (market, symbol)
                and (names is None or f.name in names)]  # fmt: skip
        found = _latest(mine, self._seen(known_on))
        if not found:
            raise DataGap("no_figures", f"there are no such figures of {symbol} for that day")
        return found

    def series(self, name: str, *, known_on: date | None = None) -> Listed:
        found = _latest(self._points.get(name, []), self._seen(known_on))
        if not found:
            raise DataGap("no_series", f"there is no series called {name} for that day")
        return Listed(found)

    def nav(
        self, scheme: str, start: date, end: date | None = None, *, known_on: date | None = None
    ) -> Bars:
        last = min(end or self.today, self._seen(known_on))
        rows = tuple(r for r in self._navs.get(scheme, []) if start <= r.day <= last)
        if not rows:
            raise DataGap("no_nav", f"there are no values of fund {scheme} for those days")
        return Bars(symbol=scheme, market="IN", currency="INR", adjusted=False, rows=rows,
                    source=self.ref(f"nav:{scheme}"))  # fmt: skip

    def members(self, index: str, on: date | None = None) -> list[Instrument]:
        day = on or self.today
        held = [s for s, since, until in self._members.get(index, [])
                if since <= day and (until is None or day <= until)]  # fmt: skip
        if not held:
            raise DataGap("no_members", f"the members of {index} on {day} are not known")
        return [self.instrument(s) for s in held]

    def news(
        self, symbols: list[str] | None = None, *, days: int = 7, known_on: date | None = None
    ) -> list[NewsItem]:
        if self._news is None:
            raise DataGap("no_source", "no news source is set up")
        seen = self._seen(known_on)
        found = [
            n for n in self._news
            if seen - timedelta(days) < n.published_at.date() <= seen
            and (symbols is None or set(symbols) & set(n.symbols))
        ]  # fmt: skip
        return sorted(found, key=lambda n: n.published_at, reverse=True)

    def events(
        self, start: date, end: date, *, symbols: list[str] | None = None, market: Market = "IN",
        known_on: date | None = None, as_far: bool = False,
    ) -> Listed:  # fmt: skip
        if self._events is None:
            raise DataGap("no_source", "no event source is set up")
        found = [
            e for m, e in self._events
            if m == market and start <= e.day <= end and (symbols is None or e.symbol in symbols)
            and (known_on is None or (e.known_on or e.day) <= known_on)
        ]  # fmt: skip
        return Listed(sorted(found, key=lambda e: (e.day, e.symbol)))

    def trading_days(self, start: date, end: date, *, market: Market = "IN") -> Listed:
        return Listed(d for d in weekdays(start, (end - start).days + 1)
                      if d <= end and d not in self._holidays)  # fmt: skip

    def chain(self, symbol: str, day: date | None = None, *, known_on: date | None = None) -> Chain:
        seen = self._seen(known_on)
        days = [d for s, d in self._chains if s == symbol and d <= seen and day in (None, d)]
        if not days:
            raise DataGap("no_chain", f"there are no futures and options of {symbol} for that day")
        return self._chains[symbol, max(days)]

    def rule(self, name: str, on: date | None = None) -> Rule:
        if name not in self._rules:
            return rulebook.value(name, on or self.today)
        day = on or self.today
        for rule in self._rules[name]:
            if (rule.start or date.min) <= day <= (rule.end or date.max):
                return rule
        raise DataGap("no_rule_for_day", f"the rule book has no {name} for {day}")

    def search(self, text: str, *, days: int = 30) -> list[NewsItem]:
        """What was added with `headline(..., kind="web")`."""
        found = [n for n in self._news or [] if n.kind == "web"]
        if not found:
            raise DataGap("no_source", "no web search is set up")
        return found


def _path(price: float, trend: float, wiggle: float, days: int, seed: int) -> list[float]:
    chance = random.Random(seed)
    closes = [price]
    for _ in range(days - 1):
        closes.append(closes[-1] * (1 + (trend + chance.gauss(0, 1) * wiggle) / 100))
    return closes


def _bars(on: list[date], closes: list[float], volume: float, wiggle: float) -> list[Bar]:
    """Each day opens at the close before it."""
    made, before = [], closes[0]
    for day, close in zip(on, closes, strict=True):
        reach = wiggle / 200
        made.append(
            Bar(
                day=day, open=before, high=max(before, close) * (1 + reach),
                low=min(before, close) * (1 - reach), close=close, volume=volume,
            )
        )  # fmt: skip
        before = close
    return made


def _latest(figures: list[Figure], seen: date) -> list[Figure]:
    """For each period, the version that was public on that day."""
    held: dict[tuple, Figure] = {}
    for figure in sorted(figures, key=lambda f: f.known_on):
        if figure.known_on <= seen:
            held[figure.name, figure.period, figure.period_end] = figure
    return sorted(held.values(), key=lambda f: (f.period_end, f.name))


def _contract(kind, expiry, strike, price: float, oi: float, lot_size: int) -> Contract:
    price = max(round(price, 2), 0.05)
    return Contract(
        kind=kind, expiry=expiry, strike=strike, open=price, high=price, low=price, close=price,
        settle=price, volume=oi / 10, open_interest=oi, oi_change=0, lot_size=lot_size,
    )  # fmt: skip


def _black_scholes(spot: float, strike: float, iv: float, years: float) -> float:
    """A call, with no interest."""
    spread = iv * math.sqrt(years)
    d1 = math.log(spot / strike) / spread + spread / 2
    normal = [0.5 * (1 + math.erf(x / math.sqrt(2))) for x in (d1, d1 - spread)]
    return spot * normal[0] - strike * normal[1]
