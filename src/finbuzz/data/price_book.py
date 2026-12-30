"""Daily prices: the first source that can answer, and what the others said. For Indian shares the
level comes from the exchange's own files, see `real_prices`."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from itertools import pairwise
from statistics import median
from typing import NamedTuple

from finbuzz.core.contracts import SourceRef
from finbuzz.core.db import Database
from finbuzz.data import archive, lists, reading, real_prices
from finbuzz.data.adjust import adjust, by_day, place
from finbuzz.data.asking import Desk, Reply, Want, as_gap
from finbuzz.data.contracts import Bar, Bars, DataGap, Market
from finbuzz.data.order import PRICES, SAVED, SPLITS_FROM, settled
from finbuzz.data.real_prices import CHECK, EXCHANGE, Real
from finbuzz.data.registry import sources
from finbuzz.data.renames import Renames, Span
from finbuzz.data.symbols import INDICES

CURRENCY = {"IN": "INR", "FX": "INR"}
OVERLAP = timedelta(10)
# A source may be a day behind; then it is asked again, but not every minute.
ASK_AGAIN = timedelta(hours=2)
OLD_AFTER = timedelta(7)
"""Prices that end earlier than this before the wanted day are not a full answer."""
LONGEST_HOLE = timedelta(7)
"""No market we read was closed for longer."""
FULL_ARCHIVE = 0.9
"""Part of the weekdays an archive must hold. The rest are holidays."""
FEW_DAYS = 4
"""So many weekdays may be holidays, however short the period is."""
WHOLE_FILE, AROUND = 0.5, 5
"""A day's file with less than this part of the shares of the days around it was cut off."""
HOW = ("The exchange's lists of the past come with “NSE (earlier years)”, which a "
       "person starts on the page Sources")  # fmt: skip
LEVEL_SINCE = ("NSE's own files are here from {:%d %b %Y} on. Before that day the real price is "
               "worked out from Yahoo Finance, which does not always say when it corrected old "
               "prices. “NSE (earlier years)” on the page Sources would settle it.")  # fmt: skip
NO_SPLITS = ("CRYPTO", "FX", "GLOBAL")
LIMIT, TICKS = 0.2, 0.1
"""The widest daily limit of a share on NSE and BSE, and two steps of the price in rupees."""


class Seen(NamedTuple):
    """The days that are wanted, and the day the reader stands on (None: today)."""

    start: date
    end: date
    known_on: date | None
    today: date

    @property
    def day(self) -> date:
        return self.known_on or self.today


class Got(NamedTuple):
    rows: list[Bar]
    source: str
    at: datetime
    digest: str = ""
    failed: Reply | None = None
    """The source does not answer now; these rows came earlier and miss some days."""
    unsure: bool = False
    """The source may have corrected them for splits already. It does not say."""
    notes: tuple[str, ...] = ()


@dataclass
class _Search:
    """What is still missing for one symbol, and why."""

    failed: dict[str, Reply | str] = field(default_factory=dict)
    got: Got | None = None
    spare: Got | None = None

    def hear(self, source: str, found: Got | Reply | str, whole: bool) -> None:
        if not isinstance(found, Got):
            self.failed[source] = found
        elif whole and not found.failed:
            self.got = found
        else:
            if found.failed:
                self.failed[source] = found.failed
            if self.spare is None or len(found.rows) > len(self.spare.rows):
                self.spare = found

    @property
    def best(self) -> Got | None:
        return self.got or self.spare


class PriceBook:
    def __init__(self, db: Database, desk: Desk, ref: Callable[..., SourceRef]) -> None:
        self._db, self._desk, self._ref = db, desk, ref

    def get(
        self, symbols: list[str], seen: Seen, market: Market, adjusted: bool,
        only: str = "",
    ) -> tuple[dict[str, Bars], dict[str, DataGap]]:  # fmt: skip
        asked = {s: _Search() for s in symbols}
        for source in (only,) if only else PRICES[market]:
            left = [s for s, held in asked.items() if held.got is None]
            if not left:
                break
            for symbol, found in self._from(source, market, left, seen).items():
                whole = isinstance(found, Got) and not self.lacks(symbol, found, seen, market)
                asked[symbol].hear(source, found, whole)
        made = {} if only or market != "IN" else self._real(asked, seen, adjusted)
        gaps = {
            s: as_gap(f"there are no prices of {s} for those days", held.failed)
            for s, held in asked.items() if held.best is None and s not in made
        }  # fmt: skip
        good = {s: held for s, held in asked.items() if held.best and s not in made}
        return made | self._made(good, seen, market, adjusted), gaps

    def lacks(self, symbol: str, got: Got, seen: Seen, market: Market) -> list[str]:
        """What is missing from these prices. By weekdays: the list of trading days is itself made
        from prices."""
        said = self._holes(symbol, got.rows, seen, market, sources()[got.source].title)
        wanted, _ = settled(market, seen.end, datetime.now(UTC))
        if got.rows[-1].day < wanted - OLD_AFTER:
            said.append(f"The last price of {symbol} is from {got.rows[-1].day:%d %b %Y}.")
        return said

    def _holes(
        self, symbol: str, rows: list[Bar], seen: Seen, market: Market, title: str
    ) -> list[str]:
        said = []
        if rows[0].day > seen.start + OLD_AFTER and not self._listed_near(symbol, rows[0], market):
            said.append(
                f"{title} has no price of {symbol} before {rows[0].day:%d %b %Y}. Either it was "
                "not traded then, or older days are missing."
            )
        for a, b in pairwise(rows):
            if b.day - a.day > LONGEST_HOLE:
                said.append(
                    f"There is no price of {symbol} between {a.day:%d %b %Y} and {b.day:%d %b %Y}."
                )
        open_days = _weekdays(rows[0].day, rows[-1].day)
        if not said and open_days - len(rows) > max(FEW_DAYS, (1 - FULL_ARCHIVE) * open_days):
            said.append(
                f"{open_days - len(rows)} of {open_days} weekdays have no price of {symbol}."
            )
        return said

    def _listed_near(self, symbol: str, first: Bar, market: Market) -> bool:
        """The exchange's own list says that it was not traded before."""
        with self._db.shared() as conn:
            rows = reading.instruments(conn, market, [symbol]).get(symbol, [])
        days = [r["listed_on"] for r in rows if r["listed_on"]]
        return bool(days) and max(days) >= first.day - OLD_AFTER

    # The level of the exchange

    def _real(self, asked: dict[str, _Search], seen: Seen, adjusted: bool) -> dict[str, Bars]:
        """The shares of which the exchange's old files say something, with its prices."""
        with self._db.shared() as conn:
            known = real_prices.look(conn, asked, seen.start)
            told = reading.covered(conn, SPLITS_FROM, "prices", "IN", list(known))
            lists_ = reading.packets(conn, seen.day) if known else None
            files = [f.day for f in archive.files(conn, seen.start, seen.end)] if known else []
        made = {}
        for symbol, real in known.items():
            held = asked[symbol]
            rows = real.rows(seen.start, seen.end)
            if held.best is None or held.best.source == EXCHANGE:
                rows = _whole(rows, files, seen)
                if not rows:
                    held.failed[EXCHANGE] = "days of the exchange's files are missing"
            if not rows or self._better(held, rows):
                continue
            doubt = real.doubt(rows, seen.day) or _untold(symbol, rows, told.get(symbol), lists_)
            notes = [*self._told(symbol, held, rows, real, seen), *real.notes(rows, seen.day)]
            if adjusted and not doubt:
                rows = real.corrected(rows, seen.day)
            elif adjusted:
                notes.append(f"{doubt}. So these prices are not corrected for splits.")
            elif rows[0].day < min(real.held) - OLD_AFTER:
                notes.append(LEVEL_SINCE.format(min(real.held)))
            made[symbol] = Bars(
                symbol=symbol, market="IN", currency=CURRENCY["IN"], notes=tuple(notes),
                adjusted=adjusted and not doubt, rows=tuple(rows), source=self._both(symbol, real),
                ended=end.last if (end := real.ended(seen.day)) else None,
            )  # fmt: skip
        return made

    def _better(self, held: _Search, rows: list[Bar]) -> bool:
        """Has another file of the exchange more days?"""
        best = held.best
        return best is not None and best.source != CHECK and len(best.rows) > len(rows)

    def _told(
        self, symbol: str, held: _Search, rows: list[Bar], real: Real, seen: Seen
    ) -> list[str]:
        main = _main(rows, real)
        got = Got(rows, main, real.at.get(main, max(real.at.values())),
                  failed=held.best.failed if held.best else None)  # fmt: skip
        search = _Search(failed={s: w for s, w in held.failed.items() if s in PRICES["IN"]},
                         got=got)  # fmt: skip
        return self._notes(symbol, search, seen, "IN", real.ended(seen.day) is not None)

    def _both(self, symbol: str, real: Real) -> SourceRef:
        refs = [self._ref(s, f"prices:{symbol}", at) for s, at in real.at.items()]
        return together(refs)

    # One source

    def _from(
        self, source: str, market: Market, symbols: list[str], seen: Seen
    ) -> dict[str, Got | Reply | str]:
        if source in SAVED:
            return self._saved(source, market, symbols, seen)
        wants, since = self._wants(source, market, symbols, seen)
        replies = self._desk.get({w: since[s] for s, w in wants.items()})
        answers = {s: replies[w] for s, w in wants.items()}
        if not sources()[source].stored:
            return {s: _direct(source, r, seen) for s, r in answers.items()}
        with self._db.shared() as conn:
            rows = reading.prices(
                conn, source, market, symbols, seen.start, seen.end, seen.known_on
            )
            asked_since = reading.covered(conn, source, "prices", market, symbols)
            newest = reading.last_days(conn, source, market, symbols)
        wanted, _ = settled(market, seen.end, datetime.now(UTC))
        found: dict[str, Got | Reply | str] = {}
        for symbol, reply in answers.items():
            held = rows.get(symbol)
            known = symbol in asked_since and asked_since[symbol].first <= _first(seen)
            if reply.ok:
                found[symbol] = (
                    Got(held, source, reply.at, reply.digest) if held else "none for those days"
                )
            elif held and known and held[-1].day >= wanted - OLD_AFTER:
                late = reply if held[-1].day < wanted else None
                found[symbol] = Got(held, source, newest[symbol][1], failed=late)
            else:
                found[symbol] = reply
        return found

    def _wants(
        self, source: str, market: Market, symbols: list[str], seen: Seen
    ) -> tuple[dict[str, Want], dict[str, datetime]]:
        """Asks for whole years once, and later only for the newest days."""
        first, now = _first(seen), datetime.now(UTC)
        wanted, final = settled(market, seen.end, now)
        with self._db.shared() as conn:
            # A holiday has no price, so nobody is asked for one.
            if (traded := lists.last_open(conn, market, wanted)) < wanted:
                wanted, final = settled(market, traded, now)
            asked_since = reading.covered(conn, source, "prices", market, symbols)
            newest = reading.last_days(conn, source, market, symbols)
        wants, since = {}, {}
        for symbol in symbols:
            start, last = first, newest[symbol][0] if symbol in newest else None
            if last and symbol in asked_since and asked_since[symbol].first <= first:
                # From where the last answer ended, although that is before the wanted days:
                # otherwise a hole would stay.
                start = min(last, asked_since[symbol].up_to) - OVERLAP
            wants[symbol] = Want(source, "prices", market, symbol, start)
            behind = last is None or last < wanted
            since[symbol] = max(final, now - ASK_AGAIN) if behind else final
        return wants, since

    def _saved(
        self, source: str, market: Market, symbols: list[str], seen: Seen
    ) -> dict[str, Got | Reply | str]:
        weekdays = _weekdays(seen.start, seen.end)
        with self._db.shared() as conn:
            files = reading.archive_days(conn, source, market, seen.start, seen.end)
            old, days = {}, []
            if source == EXCHANGE and market == "IN":
                days = archive.files(conn, seen.start, seen.end)
                old = archive.prices(conn, archive.lines(conn, symbols, archive.days(conn)),
                                     seen.start, seen.end) if days else {}  # fmt: skip
            have = {f.day for f in files}
            files = sorted([*files, *(f for f in days if f.day not in have)])
            cut = _cut_off(files)
            first = _unbroken([f.day for f in files if f not in cut])
            wanted, _ = settled(market, seen.end, datetime.now(UTC))
            if first is None or files[-1].day < wanted - OLD_AFTER:
                said = f"only {len(files) - len(cut)} of about {weekdays} days are here"
                return dict.fromkeys(symbols, said)
            # The files hold each share under the name it had that day.
            renames = Renames(conn, symbols) if market == "IN" else None
            spans = {s: renames.spans(s) if renames else [Span(s, None, None)] for s in symbols}
            names = sorted({n.name for held in spans.values() for n in held})
            held = reading.prices(conn, source, market, names, seen.start, seen.end, seen.known_on)
            came = {s: at for s, (_, at) in
                    reading.last_days(conn, source, market, names).items()}  # fmt: skip
        notes = tuple(
            f"The file of {f.day:%d %b %Y} holds only {f.names} shares, far fewer than the days "
            "around it, so it was cut off." for f in cut
        )  # fmt: skip
        found: dict[str, Got | Reply | str] = {}
        for symbol in symbols:
            rows = [b for n in spans[symbol] for b in held.get(n.name, [])
                    if n.holds(b.day) and b.day >= first]  # fmt: skip
            have = {b.day for b in rows}
            rows += [b for b in old.get(symbol, []) if b.day not in have and b.day >= first]
            at = [came[n.name] for n in spans[symbol] if n.name in came] or [datetime.now(UTC)]
            found[symbol] = (
                Got(sorted(rows, key=lambda b: b.day), source, max(at), notes=notes)
                if rows else "not in the exchange's files"
            )  # fmt: skip
        return found

    # Putting it together

    def _made(
        self, good: dict[str, _Search], seen: Seen, market: Market, adjusted: bool
    ) -> dict[str, Bars]:
        with self._db.shared() as conn:
            acts = {}
            for source in {held.best.source for held in good.values()}:
                mine = [s for s, held in good.items() if held.best.source == source]
                acts |= reading.actions(conn, market, mine, seen.day, source)
            told = reading.covered(conn, SPLITS_FROM, "prices", market, list(good))
            # The exchange's own lists name every split too, for the days we hold them.
            packets = reading.packets(conn, seen.day) if market == "IN" else None
            told |= {s: packets for s, held in good.items()
                     if packets and s not in told and held.best.source == "nse_files"}  # fmt: skip
        made = {}
        for symbol, asked in good.items():
            held = asked.best
            refs = [self._ref(held.source, f"prices:{symbol}", held.at, held.digest)]
            rows, doubt = held.rows, ""
            if adjusted:
                used = [a for a in acts.get(symbol, []) if a["kind"] in reading.SHARES
                        and a["ex_day"] > rows[0].day]  # fmt: skip
                refs += [self._ref(a["source"], f"splits:{symbol}", a["received_at"])
                         for u in used for a in (u, *u["others"])]  # fmt: skip
                rows, doubt = _corrected(symbol, held, market, used, told.get(symbol))
            elif held.unsure:
                doubt = _may_be_corrected(symbol, held)
            made[symbol] = Bars(
                symbol=symbol, market=market, currency=CURRENCY.get(market, "USD"),
                adjusted=adjusted and not doubt, rows=tuple(rows), source=together(refs),
                notes=(*self._notes(symbol, asked, seen, market), *([doubt] if doubt else [])),
            )  # fmt: skip
        return made

    def _notes(
        self, symbol: str, asked: _Search, seen: Seen, market: Market, ended: bool = False
    ) -> list[str]:
        got = asked.best
        title = sources()[got.source].title
        notes = [
            f"{sources()[s].title} gave nothing ({why if isinstance(why, str) else why.reason}); "
            f"these prices are from {title}."
            for s, why in asked.failed.items() if s not in SAVED and s != got.source
        ]  # fmt: skip
        lacks = self.lacks(symbol, got, seen, market)
        if ended:
            return [*notes, *(text for text in lacks if "The last price" not in text), *got.notes]
        if got.failed:
            notes.append(f"{title} does not answer now; these prices were received before.")
            if not any("The last price" in text for text in lacks):
                lacks.append(f"The last price of {symbol} is from {got.rows[-1].day:%d %b %Y}.")
        if market == "CRYPTO":
            notes.append(
                "Volume is in coins. That of Yahoo Finance counts many exchanges and is worked out "
                "from dollars; that of Binance counts only its own trades."
            )
        return [*notes, *lacks, *got.notes]


def _main(rows: list[Bar], real: Real) -> str:
    """Whose prices most of these are."""
    ours = sum(b.day in real.held for b in rows)
    return EXCHANGE if CHECK not in real.at or 2 * ours >= len(rows) else CHECK


def _whole(rows: list[Bar], files: list[date], seen: Seen) -> list[Bar]:
    """From the day on from which no file is missing. A day that has a file without the share had
    no trade in it, so a halt is no hole."""
    here = sorted({*files, *(b.day for b in rows)})
    first = _unbroken(here)
    wanted, _ = settled("IN", seen.end, datetime.now(UTC))
    if first is None or here[-1] < wanted - OLD_AFTER:
        return []
    return [b for b in rows if b.day >= first]


def _untold(
    symbol: str, rows: list[Bar], told: reading.Covered | None, lists_: reading.Covered | None
) -> str:
    """Why nobody can say whether these prices need a correction. One list that covers them is
    enough: the relation of the two prices shows what Yahoo does not name."""
    first, last = rows[0].day, rows[-1].day
    if any(t and t.first <= first and t.up_to >= last for t in (told, lists_)):
        return ""
    if best := max((t for t in (told, lists_) if t and t.first <= first),
                   key=lambda t: t.up_to, default=None):  # fmt: skip
        return f"Splits and bonuses of {symbol} are known only up to {best.up_to:%d %b %Y}"
    return f"No source could say whether {symbol} had a split or bonus in that time. {HOW}"


def _corrected(
    symbol: str, held: Got, market: Market, used: list[dict], told: reading.Covered | None
) -> tuple[list[Bar], str]:
    """The prices corrected for splits, or as they came and why they cannot be corrected."""
    doubt = _doubt(symbol, held, market, used, told)
    steps = by_day((a["ex_day"], a["value"]) for a in used)
    placed = [(place(held.rows, day, factor), factor) for day, factor in steps]
    if not doubt and any(day is None for day, _ in placed):
        doubt = f"A split or bonus of {symbol} is named, but these prices do not show it"
    if doubt:
        return held.rows, f"{doubt}. So these prices are not corrected for splits."
    rows = adjust(held.rows, placed, date.max)
    if doubt := _jump(symbol, market, rows):
        return held.rows, f"{doubt}. So these prices are not corrected."
    return rows, ""


def _jump(symbol: str, market: Market, rows: list[Bar]) -> str:
    """An opening further from the last close than any daily limit in India allows, though every
    known split is counted. On 14 October 2025 Tata Motors opened 40% lower, because its trucks
    became a company of their own: nobody lost that money, and no source named it."""
    if market != "IN" or symbol in INDICES:
        return ""
    for before, row in reversed(list(pairwise(rows))):
        if abs(row.open - before.close) <= LIMIT * before.close + TICKS:
            continue
        days = _weekdays(before.day + timedelta(1), row.day)
        low, high = before.close * (1 - LIMIT) ** days, before.close * (1 + LIMIT) ** days
        if days and not low - TICKS <= row.open <= high + TICKS:
            move = 100 * (row.open / before.close - 1)
            return (
                f"On {row.day:%d %b %Y} {symbol} opened {abs(move):.0f}% "
                f"{'below' if move < 0 else 'above'} its last close, more than any daily limit "
                "allows, and no split or bonus explains it. Perhaps a part of the company became "
                "a company of its own, or a split is missing"
            )
    return ""


def _doubt(
    symbol: str, held: Got, market: Market, used: list[dict], told: reading.Covered | None
) -> str:
    if market in NO_SPLITS or symbol in INDICES:
        return ""
    if held.unsure:
        return _may_be_corrected(symbol, held).removesuffix(".")
    first, last = held.rows[0].day, held.rows[-1].day
    if told is None or told.first > first:
        said = f"No source could say whether {symbol} had a split or bonus in that time"
        return f"{said}. {HOW}" if held.source == EXCHANGE else said
    if told.up_to < last:
        return f"Splits and bonuses of {symbol} are known only up to {told.up_to:%d %b %Y}"
    return next((a["note"] for a in used if a["note"]), "")


def _may_be_corrected(symbol: str, held: Got) -> str:
    return (
        f"{sources()[held.source].title} does not say whether it corrected old prices of {symbol} "
        "for splits, and it could not be worked out."
    )


def _weekdays(first: date, last: date) -> int:
    whole, rest = divmod((last - first).days + 1, 7)
    return whole * 5 + sum((first + timedelta(n)).weekday() < 5 for n in range(rest))


def _unbroken(days: list[date]) -> date | None:
    """Where the newest stretch of days begins that lacks no more than holidays. None: no days."""
    first = None
    for n in range(len(days) - 1, -1, -1):
        held, open_days = len(days) - n, _weekdays(days[n], days[-1])
        if open_days - held > max(FEW_DAYS, (1 - FULL_ARCHIVE) * open_days):
            break
        first = days[n]
    return first


def _cut_off(files: list[reading.DayFile]) -> list[reading.DayFile]:
    """Days whose file holds far fewer shares than those around it."""
    found = []
    for n, one in enumerate(files):
        around = [f.names for f in files[max(0, n - AROUND) : n + AROUND + 1] if f is not one]
        if around and one.names < WHOLE_FILE * median(around):
            found.append(one)
    return found


def _direct(source: str, reply: Reply, seen: Seen) -> Got | Reply | str:
    """From a source that may not be stored: straight from its reply."""
    if not reply.ok or reply.found is None:
        return reply
    rows = [r.bar for r in reply.found.prices if seen.start <= r.bar.day <= seen.end]
    if not rows:
        return "none for those days"
    return Got(sorted(rows, key=lambda b: b.day), source, reply.at, reply.digest,
               unsure=reply.found.as_given)  # fmt: skip


def _first(seen: Seen) -> date:
    return date(seen.start.year, 1, 1)


def together(refs: list[SourceRef]) -> SourceRef:
    """One source for a value made from several: only what all of them allow."""
    first = refs[0]
    others = [r for r in refs[1:] if r.provider != first.provider]
    if not others:
        return first
    rights = first.rights
    for other in others:
        rights = rights.model_copy(
            update={
                use: getattr(rights, use) and held
                for use, held in other.rights.model_dump(exclude={"delay_min"}).items()
            }
        )
    added = sorted({r.provider for r in others})
    return first.model_copy(
        update={"rights": rights, "dataset": f"{first.dataset} (with {', '.join(added)})"}
    )
