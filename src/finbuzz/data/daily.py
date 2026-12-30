"""The daily archive: once a day the fetch program renews what can be lost if nobody asks that day.

Index members, headlines, company figures and series that were used lately, as first seen, and the
files the user saved. A source that waits for a person's switch is left out until it is on.

Prices are renewed too, but only of whole index lists. A question tells a provider which share
interests the person, so a share that is in no list is asked for only if the owner wants that.
They are put in the queue a few at a time: a person's own question never waits behind a list.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from functools import cache
from weakref import WeakKeyDictionary

import psycopg

from finbuzz.core.config import Settings
from finbuzz.data import lists, power, reading
from finbuzz.data.canaries import ALL, CHECK, EVERY
from finbuzz.data.order import FLOWS, INDIA, NEWS_FEEDS, RATES, months, over
from finbuzz.data.registry import sources

AFTER = time(18, 30)
"""India time. By then the day's prices are final and the exchange's files can be saved."""
USED_WITHIN = timedelta(30)
MOST = 300
INDICES = ("NIFTY50", "NIFTYNEXT50", "NIFTY500")
NOT_REPEATED = ("search", "import", "file", "prices", "values", CHECK)
MEMBERS_EVERY = timedelta(14)
"""A person's work asks for a list that is a week old. If the archive always came first, nobody
could see that the list is still used."""
MOST_PRICES = 1500
"""Shares asked for in one day. The rest waits for the next."""
AT_ONCE = 3
"""The fetch program has five helpers. One more may fetch a file of the exchange, so one stays
free for a person."""
LOOK_AGAIN = timedelta(minutes=5)
"""When there is nothing to ask for, or nobody to ask."""
GONE_AFTER = timedelta(30)
"""A share that left its list and that the source does not know is tried again after this."""
FAILED_DAYS = 3
LATE = "The daily pass brought no prices of "
NEVER = datetime.min.replace(tzinfo=UTC)
_quiet: WeakKeyDictionary[psycopg.Connection, datetime] = WeakKeyDictionary()


def day_of(now: datetime) -> date:
    here = now.astimezone(INDIA)
    return here.date() if here.time() >= AFTER else here.date() - timedelta(1)


def run_if_due(
    conn: psycopg.Connection, now: datetime, own_shares: bool | None = None
) -> int | None:
    """How many questions were put in the queue. None: nothing is left to do for this day."""
    put = _once_a_day(conn, now)
    prices = _prices(conn, now, _own_shares() if own_shares is None else own_shares)
    return (put or 0) + prices if prices else put


@cache
def _own_shares() -> bool:
    return Settings().finbuzz_daily_own_shares


def _once_a_day(conn: psycopg.Connection, now: datetime) -> int | None:
    day = day_of(now)
    with conn.transaction():
        new = conn.execute(
            "INSERT INTO market.daily (day) VALUES (%s) ON CONFLICT DO NOTHING RETURNING day",
            (day,),
        ).fetchone()
        if new is None:
            return None
        wanted = [*_fixed(conn, now), *_used(conn), *_checks(conn)]
        on, fresh = _switched_on(conn), _fresh_lists(conn, now)
        may = [
            w for w in dict.fromkeys(wanted)
            if not sources()[w[0]].unused and (not sources()[w[0]].ask_first or w[0] in on)
            and not (w[1] == "members" and w[3] in fresh)
        ][:MOST]  # fmt: skip
        with conn.cursor() as cursor:
            cursor.executemany(
                "INSERT INTO market.requests (source, dataset, market, key, start_day, daily) "
                "VALUES (%s, %s, %s, %s, %s, true) ON CONFLICT DO NOTHING",
                may,
            )
        conn.execute("UPDATE market.daily SET asked = %s WHERE day = %s", (len(may), day))
    return len(may)


def _fixed(conn: psycopg.Connection, now: datetime) -> list[tuple]:
    """RBI shows only the rates of the day, so a day that is not read is lost."""
    ever = date(1900, 1, 1)
    asked = months(now.date())
    told = reading.covered(conn, FLOWS.source, FLOWS.dataset, "", list(asked))
    open_ones = [m for m, final in asked.items()
                 if not final or m not in told or told[m].up_to < final]  # fmt: skip
    return [
        ("nse_files", "import", "", "", ever),
        (RATES.source, RATES.dataset, "", "", ever),
        *((FLOWS.source, FLOWS.dataset, "", month, ever) for month in ("", *open_ones)),
        *(("index_history", "members", "IN", i, ever) for i in INDICES),
        ("index_history", "renames", "IN", "", ever),
        *((source, "news", "", feed, ever) for source, feed in NEWS_FEEDS),
    ]


def _fresh_lists(conn: psycopg.Connection, now: datetime) -> set[str]:
    rows = conn.execute(
        "SELECT DISTINCT key FROM market.requests WHERE dataset = 'members' AND status = 'done' "
        "AND done_at > %s",
        (now - MEMBERS_EVERY,),
    )
    return {r["key"] for r in rows}


def _used(conn: psycopg.Connection) -> list[tuple]:
    """What a person's work asked for lately, from its newest start day."""
    rows = conn.execute(
        "SELECT DISTINCT ON (source, dataset, market, key) source, dataset, market, key, "
        "start_day FROM market.requests WHERE status = 'done' AND NOT daily "
        "AND dataset <> ALL(%s) AND done_at > now() - %s "
        "ORDER BY source, dataset, market, key, done_at DESC",
        (list(NOT_REPEATED), USED_WITHIN),
    ).fetchall()
    return [tuple(r.values()) for r in rows if r["source"] in sources() and _kept(r["source"])]


def _kept(source: str) -> bool:
    return sources()[source].stored


def _checks(conn: psycopg.Connection) -> list[tuple]:
    """Once a week, and only sources that are in use."""
    rows = conn.execute(
        "SELECT source FROM market.source_state WHERE missing = '' AND last_ok > now() - %s "
        "AND (checked_at IS NULL OR checked_at < now() - %s)",
        (USED_WITHIN, EVERY),
    )
    return [(r["source"], CHECK, "", "", date(1900, 1, 1)) for r in rows if r["source"] in ALL]


def _switched_on(conn: psycopg.Connection) -> set[str]:
    waiting = [s.name for s in sources().values() if s.ask_first]
    rows = conn.execute(
        "SELECT s FROM unnest(%s::text[]) AS s WHERE market.switched_on(s)", (waiting,)
    )
    return {r["s"] for r in rows}


# Prices


def wanted(conn: psycopg.Connection, market: str, now: datetime) -> date:
    """The newest trading day whose prices the pass brings now."""
    return lists.last_open(conn, market, min(over(market, now), day_of(now)))


def _prices(conn: psycopg.Connection, now: datetime, own_shares: bool) -> int:
    """Puts the next few questions in the queue. Called every two seconds, so it looks at the
    lists only when there is room."""
    if now < _quiet.get(conn, now):
        return 0
    waiting = conn.execute(
        "SELECT count(*) FILTER (WHERE daily AND dataset = 'prices') AS ours, "
        "count(*) FILTER (WHERE NOT daily) AS theirs FROM market.requests "
        "WHERE status IN ('queued', 'working')"
    ).fetchone()
    if waiting["theirs"] or waiting["ours"] >= AT_ONCE:
        return 0
    held = lists.stored(conn, day_of(now))
    used = lists.used(conn, held)
    next_ones = _next(conn, now, held, used, own_shares) if power.enough() else []
    if not next_ones:
        _quiet[conn] = now + LOOK_AGAIN
        if not waiting["ours"]:
            _say_what_is_late(conn, now, held, used)
        return 0
    with conn.cursor() as cursor:
        cursor.executemany(
            "INSERT INTO market.requests (source, dataset, market, key, start_day, daily, "
            "asked_at) VALUES (%s, 'prices', %s, %s, %s, true, %s) ON CONFLICT DO NOTHING",
            [(lists.source_of(market), market, symbol, start, now)
             for (market, symbol), start in next_ones[: AT_ONCE - waiting["ours"]]],
        )  # fmt: skip
    return len(next_ones[: AT_ONCE - waiting["ours"]])


def _next(
    conn: psycopg.Connection, now: datetime, held: dict[str, lists.Members], used: list[str],
    own_shares: bool,
) -> list[tuple[lists.Share, date]]:  # fmt: skip
    """What is still to ask for today: indices, then who waited longest, then shares that left."""
    begun = datetime.combine(day_of(now), AFTER, INDIA)
    # A question that came while the source rested was never sent.
    tried = {
        (r["market"], r["key"]): r["at"] for r in conn.execute(
            "SELECT market, key, max(asked_at) AS at FROM market.requests "
            "WHERE daily AND dataset = 'prices' AND reason_code <> 'resting' GROUP BY market, key"
        )
    }  # fmt: skip
    today = {share for share, at in tried.items() if at >= begun}
    if len(today) >= MOST_PRICES:
        return []
    resting = {r["source"] for r in conn.execute(
        "SELECT source FROM market.source_state WHERE rests_until > now() OR missing <> ''"
    )}  # fmt: skip
    current = lists.renewed_of(conn, held, used, own_shares)
    known = set(current)
    left = [s for s in lists.former(held, used)
            if s not in known and (s not in tried or tried[s] < now - GONE_AFTER)]  # fmt: skip
    markets = {m for m, _ in (*current, *left)}
    until = {m: wanted(conn, m, now) for m in markets if lists.source_of(m) not in resting}
    asks = lists.missing(conn, [s for s in current if s[0] in until], until, day_of(now))
    # Prices of a share that left do not go on: only the years before are filled.
    ever = dict.fromkeys(until, date.min)
    asks |= lists.missing(conn, [s for s in left if s[0] in until], ever, day_of(now))
    order = {s: n for n, s in enumerate((*current, *left))}

    def turn(share: lists.Share) -> tuple:
        at = tried.get(share)
        return share not in known, share[1] not in lists.INDICES, at or NEVER, order[share]

    ready = [s for s in asks if s not in today]
    room = MOST_PRICES - len(today)
    return [(s, asks[s]) for s in sorted(ready, key=turn)][:room]


def _say_what_is_late(
    conn: psycopg.Connection, now: datetime, held: dict[str, lists.Members], used: list[str]
) -> None:
    """A list that was asked for in vain on three market days in a row is said where the state of
    its source is shown. One share that fails is not a sign: it may have been delisted."""
    for source in {lists.source_of(lists.market_of(i)) for i in held}:
        names = [
            lists.title(i) for i in used
            if lists.source_of(lists.market_of(i)) == source and _late(conn, now, i, held[i].now)
        ]  # fmt: skip
        said = f"{LATE}{', '.join(names)} on the last {FAILED_DAYS} market days" if names else ""
        # What the weekly check said stays in front of it.
        row = conn.execute(
            "SELECT check_result FROM market.source_state WHERE source = %s", (source,)
        ).fetchone()
        before = row["check_result"] if row else ""
        checked = before.split(LATE)[0].removesuffix(". ")
        after = ". ".join(filter(None, (checked, said)))
        if after != before:
            conn.execute(
                "UPDATE market.source_state SET check_result = %s, "
                "checked_at = coalesce(checked_at, now()) WHERE source = %s",
                (after, source),
            )


def _late(conn: psycopg.Connection, now: datetime, index: str, members: tuple[str, ...]) -> bool:
    market, days = lists.market_of(index), [lists.last_open(conn, "IN", day_of(now))]
    while len(days) < FAILED_DAYS:
        days.append(lists.last_open(conn, "IN", days[-1] - timedelta(1)))
    told = reading.covered(conn, lists.source_of(market), "prices", market, list(members))
    if 2 * sum(c.up_to >= days[-1] for c in told.values()) >= len(members):
        return False
    rows = conn.execute(
        "SELECT (asked_at AT TIME ZONE 'Asia/Kolkata' - %s)::date AS day, "
        "key = ANY(%s) AS mine, count(*) FILTER (WHERE status = 'done') AS came, "
        "count(*) FILTER (WHERE status = 'failed') AS failed FROM market.requests "
        "WHERE daily AND dataset = 'prices' AND market = %s AND asked_at >= %s GROUP BY 1, 2",
        (timedelta(hours=AFTER.hour, minutes=AFTER.minute), list(members), market,
         datetime.combine(days[-1], AFTER, INDIA)),
    ).fetchall()  # fmt: skip
    # When the source fails at once, only the questions before those of this list were sent.
    counts = {r["day"]: r for r in sorted(rows, key=lambda r: r["mine"])}
    return all(d in counts and counts[d]["failed"] > counts[d]["came"] for d in days)
