"""The prices that Finbuzz keeps of whole index lists, and renewing one list by hand."""

from __future__ import annotations

from collections import Counter
from datetime import UTC, date, datetime
from functools import cache
from typing import NamedTuple

import psycopg
from pydantic import Field

from finbuzz.core.config import Settings
from finbuzz.data import daily, lists, power, rulebook
from finbuzz.data.asking import Desk, Reply, Want, fetch_runs
from finbuzz.data.names import LIST_LASTS
from finbuzz.data.order import INDIA
from finbuzz.data.registry import ref, sources
from finbuzz.data.symbols import INDICES, clean
from finbuzz.services.data_look import SERVICE, day
from finbuzz.services.data_sources import _founder_only
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Given, Table, capability

AT_ONCE = 20
"""So few that another question does not wait long behind them."""
MOST_ROWS = 200
STOPS = ("fetch_off", "resting", "no_key")
"""Answers after which no other share would get one."""
HOLES = (
    "A hole is a day on which the index or most of the list has a price and this share has none. "
    "It may have been suspended that day."
)
COLUMNS = ["List", "Shares", "With prices", "Held to", "Behind", "Holes", "Last renewed",
           "Still to fill"]  # fmt: skip


@cache
def _settings() -> Settings:
    return Settings()


def _own_shares() -> bool:
    return _settings().finbuzz_daily_own_shares


def _archive_on() -> bool:
    return _settings().finbuzz_daily_archive


class State(NamedTuple):
    index: str
    shares: tuple[str, ...]
    kept: dict[str, lists.Kept]
    holes: list[lists.Hole]
    wanted: date
    """The newest trading day that the pass has brought or should have brought."""
    unfilled: tuple[str, ...]
    """Without the ten years."""
    behind: tuple[str, ...]
    """Filled, but without the newest days."""
    told: dict[str, lists.Told]

    @property
    def title(self) -> str:
        return lists.title(self.index)

    @property
    def held_to(self) -> date | None:
        """The day on which the prices of most of its shares end."""
        ends = Counter(k.last for k in self.kept.values())
        return max(ends, key=lambda d: (ends[d], d)) if ends else None

    @property
    def missing_days(self) -> int:
        return sum(k.holes for k in self.kept.values())

    @property
    def ran(self) -> tuple[str, datetime] | None:
        """The last pass. Without one, the last answer to a person's question."""
        good = [t for t in self.told.values() if t.ok]
        by_pass = [t.at for t in good if t.by_pass]
        if by_pass:
            return "last pass", max(by_pass)
        return ("last renewed by hand", max(t.at for t in good)) if good else None

    @property
    def renewed(self) -> datetime | None:
        return self.ran and self.ran[1]

    @property
    def is_kept(self) -> bool:
        """More than some shares that another list or a single look brought."""
        return len(self.kept) > lists.MOST_OF_IT * len(self.shares)

    @property
    def whole(self) -> bool:
        return not (self.unfilled or self.behind or self.missing_days)

    def said(self) -> str:
        have, n = len(self.kept), len(self.shares)
        count = f"{n} shares" if have == n else f"{have} of {n} shares"
        holes = f"{self.missing_days} holes" if self.missing_days else "no holes"
        late = f", {len(self.behind)} behind" if self.behind else ""
        ran = f"; {self.ran[0]} {self.ran[1].astimezone(INDIA):%d %b, %H:%M}" if self.ran else ""
        return f"{self.title}: {count}, held to {day(self.held_to)}{late}, {holes}{ran}"


def _state(conn: psycopg.Connection, index: str, shares: tuple[str, ...], now: datetime) -> State:
    market, asked = lists.market_of(index), list(shares)
    wanted = daily.wanted(conn, market, now)
    keys = [(market, s) for s in asked]
    today = daily.day_of(now)
    lacks = lists.missing(conn, keys, {market: wanted}, today)
    first = lists.first_day(today)
    kept, holes = lists.kept(conn, index, asked)
    return State(
        index, shares, kept, holes, wanted,
        tuple(s for m, s in lacks if lacks[m, s] == first),
        tuple(s for m, s in lacks if lacks[m, s] != first), lists.last_answers(conn, market, asked),
    )  # fmt: skip


class Nothing(Given):
    pass


@capability(
    id="data.keep_state", service=SERVICE, title="Keeping",
    does="For each index list: how many of its shares are held, up to which day, which days are "
    "missing, when the prices were last renewed, and what is still to fill", items=("N-01",),
)  # fmt: skip
def keep_state(ctx: Context, given: Nothing) -> Answer:
    _founder_only(ctx)
    ctx.source(rulebook.ours("lists that are kept"))
    now = datetime.now(UTC)
    with ctx.db.shared() as conn:
        stored = lists.stored(conn, daily.day_of(now))
        states = [_state(conn, i, m.now, now) for i, m in stored.items()]
        running = fetch_runs(conn)
    if not states:
        raise CannotDo("No index list is stored yet. The daily archive brings the first ones "
                       "after 18:30, or renew one now", "no_lists", "missing")  # fmt: skip
    some = sorted((s for s in states if s.kept), key=lambda s: (-len(s.kept), s.index))
    held = [s for s in some if s.is_kept] or some
    main = held[0] if held else None
    torn = [s.title for s in held[1:] if not s.whole]
    also = f" Also not whole: {', '.join(torn)}." if torn else ""
    whole = bool(main) and all(s.whole for s in held)
    return Answer(
        headline=f"{main.said()}.{also}" if main else "No list is kept yet: no prices of any index "
        "list are stored.",
        facts=[Fact(label="Lists with prices", value=len(held)),
               Fact(label="Shares still to fill", value=len({
                   s for x in held for s in x.unfilled}) if held else None)],
        tables=[
            Table(title="Lists", columns=COLUMNS,
                  rows=[_row(s) for s in [*held, *(s for s in states if s not in held)]]),
            Table(title="Shares without a new answer",
                  columns=["List", "Share", "Last price", "What the source said"],
                  rows=[r for s in held for r in _late(s)][:MOST_ROWS]),
            Table(title="Holes", columns=["List", "Share", "Days missing", "First of them"],
                  rows=[[s.title, *h] for s in held for h in s.holes][:MOST_ROWS]),
        ],
        notes=[*_cannot_run(running), *_too_old(stored, now), _what_it_tells(), _when(), HOLES],
        output_class="data", as_of=main and main.held_to,
        status="ok" if whole else "partial",
        reason_code="" if whole else "not_whole" if main else "nothing_kept",
        data={"lists": {s.index: {
            "shares": len(s.shares), "with_prices": len(s.kept), "held_to": s.held_to,
            "holes": s.missing_days if s.kept else None, "behind": len(s.behind),
            "still_to_fill": len(s.unfilled), "last_renewed": s.renewed} for s in states}},
    )  # fmt: skip


def _row(s: State) -> list:
    return [s.title, len(s.shares), len(s.kept), s.held_to, len(s.behind),
            s.missing_days if s.kept else None, s.renewed, len(s.unfilled)]  # fmt: skip


def _late(s: State) -> list[list]:
    rows = []
    for symbol in sorted((*s.unfilled, *s.behind)):
        told = s.told.get(symbol)
        why = "not asked yet" if told is None else (
            f"nothing newer than its last price; asked {told.at.astimezone(INDIA):%d %b}"
            if told.ok else told.why)  # fmt: skip
        rows.append([s.title, symbol, s.kept[symbol].last if symbol in s.kept else None, why])
    return rows


def _cannot_run(running: bool) -> list[str]:
    """What stands in the way now. A pass that cannot run must not look like one that did."""
    said = []
    if not _archive_on():
        said.append("The daily pass is switched off (FINBUZZ_DAILY_ARCHIVE in .env).")
    if not running:
        said.append("The fetch program is not running, so nothing is renewed until Finbuzz "
                    "is started.")  # fmt: skip
    if not power.enough():
        said.append(f"The battery is below {power.LEAST_PERCENT}%: the daily pass waits until the "
                    "Mac is plugged in.")  # fmt: skip
    return said


def _too_old(stored: dict[str, lists.Members], now: datetime) -> list[str]:
    """Services refuse such a list, so its prices are of little use."""
    old = [f"{lists.title(i)} ({day(m.known_to)})" for i, m in stored.items()
           if m.known_to + LIST_LASTS < daily.day_of(now)]  # fmt: skip
    return [f"These member lists are too old to be called the present ones: {', '.join(old)}. The "
            "open project they come from has no newer ones."] if old else []  # fmt: skip


def _what_it_tells() -> str:
    title = sources()[lists.source_of("IN")].title
    looked = (
        f" Company figures and headlines are another matter: each day {title} is asked for those "
        f"of every share whose figures or headlines you looked up in the last "
        f"{daily.USED_WITHIN.days} days."
    )
    if _own_shares():
        return (
            f"FINBUZZ_DAILY_OWN_SHARES is on: each day {title} is also asked for the shares that "
            "you asked about in the last 30 days and that are in no list. From that it learns "
            "which shares interest you, such as those you hold."
        ) + looked
    return (
        f"For daily prices {title} is asked for whole lists only, so from them it learns nothing "
        "about what you hold. A share in none of these lists is therefore not renewed by itself. "
        f"FINBUZZ_DAILY_OWN_SHARES=true in .env changes that; {title} would then see each "
        "day which shares interest you."
    ) + looked


def _when() -> str:
    return (
        f"The pass runs after {daily.AFTER:%H:%M} on market days for lists that you used in the "
        f"last {lists.USED_WITHIN.days} days or saved by hand, at most {daily.MOST_PRICES:,} "
        f"shares a day, and fills {lists.YEARS} years. Renew a list now begins with a list at once."
    )


class KeepInput(Given):
    index: str = Field(max_length=40, description="The index whose shares are renewed, such as "
                       "NIFTY50, NIFTYNEXT50 or NIFTY500")  # fmt: skip


@capability(
    id="data.keep_now", service=SERVICE, title="Renew a list now",
    does="Asks once for the missing days of every share in one index list, ten years the first "
    "time. From then on the daily pass renews that list", items=("N-01",), writes=True, slow=True,
    example={"index": "NIFTY50"},
)  # fmt: skip
def keep_now(ctx: Context, given: KeepInput) -> Answer:
    _founder_only(ctx)
    ctx.progress("Reading the list")
    ctx.data.members(given.index)  # Asked for when it is not stored, and a reason when unknown.
    now, wanted = datetime.now(UTC), clean(given.index)
    # Asked for anew in any case: that is how the daily pass sees that a person wants this list.
    Desk(ctx.db).one(Want("index_history", "members", "IN", wanted), now)
    with ctx.db.shared() as conn:
        members = lists.stored(conn, daily.day_of(now))[wanted].now
        market = lists.market_of(wanted)
        shares = [(market, s) for s in ((wanted, *members) if wanted in INDICES else members)]
        until = {market: daily.wanted(conn, market, now)}
        starts = lists.missing(conn, shares, until, daily.day_of(now))
    source = lists.source_of(market)
    ctx.source(ref(source, f"prices:{wanted}", now))
    replies = _ask(ctx, [Want(source, "prices", m, s, start) for (m, s), start in starts.items()])
    good = [w.key for w, r in replies.items() if r.ok]
    failed = {w.key: r.reason for w, r in replies.items() if not r.ok}
    if replies and not good:
        first = next(iter(replies.values()))
        raise CannotDo(f"No prices came: {first.reason}", first.code, "provider_error")
    with ctx.db.shared() as conn:
        state = _state(conn, wanted, members, now)
    waiting = len(starts) - len(replies)
    asked = f"{len(good)} of {len(starts)} were renewed. " if starts else "Nothing was missing. "
    return Answer(
        headline=asked + (f"{state.said()}." if state.kept else ""),
        facts=[Fact(label="Asked for", value=len(replies)), Fact(label="Renewed", value=len(good)),
               Fact(label="Without an answer", value=len(failed)),
               Fact(label="Not asked, because the source stopped", value=waiting)],
        tables=[Table(title="Lists", columns=COLUMNS, rows=[_row(state)]),
                Table(title="Without an answer", columns=["Share", "Why"],
                      rows=[[s, why] for s, why in failed.items()][:MOST_ROWS])],
        notes=[_what_it_tells(), HOLES], output_class="data", as_of=state.held_to,
        data={"asked": len(replies), "answered": len(good), "failed": sorted(failed),
              "not_asked": waiting},
        status="partial" if failed or waiting else "ok",
        reason_code="not_all_answered" if failed or waiting else "",
    )  # fmt: skip


def _ask(ctx: Context, wants: list[Want]) -> dict[Want, Reply]:
    """A few at a time. It ends when the source stops answering everybody."""
    desk, begun, replies = Desk(ctx.db), datetime.now(UTC), {}
    for n in range(0, len(wants), AT_ONCE):
        ctx.progress(f"Asking for prices: {n} of {len(wants)}")
        few = desk.get(dict.fromkeys(wants[n : n + AT_ONCE], begun))
        replies |= few
        if any(r.code in STOPS for r in few.values()):
            break
    return replies
