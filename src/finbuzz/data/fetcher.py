"""The fetch program: the only one that may reach data hosts, and it can see no user's data.

It answers requests from the table market.requests. A source that fails several times rests, and
one whose reply has another shape than agreed is not used until it is checked again.
"""

from __future__ import annotations

import hashlib
import itertools
import json
import logging
import os
import signal
import threading
import time
from datetime import UTC, date, datetime

import psycopg
from psycopg.rows import dict_row

from finbuzz.core.config import Settings
from finbuzz.core.db import storable
from finbuzz.core.logs import clean_logs
from finbuzz.core.network import block_outside
from finbuzz.data import canaries, collect, daily, old_days, reading, tagging
from finbuzz.data.adapters import adapters
from finbuzz.data.adjust import as_raw
from finbuzz.data.found import Ask, Found, Problem
from finbuzz.data.keep import keep
from finbuzz.data.order import SPLITS_FROM, over
from finbuzz.data.outside import Outside
from finbuzz.data.registry import Source, hosts, neighbours, sources
from finbuzz.data.saved_files import take_in
from finbuzz.data.symbols import INDICES

WANTED, READY = "market_wanted", "market_ready"
WORKERS = 5
LOOK_SECONDS = 2.0
MOST_FAILURES = 3
FIRST_REST, LONGEST_REST = 600, 6 * 3600
REPLY_MINUTES = 10
CLEAR_SECONDS = 3600
KEEP_DAYS = 180
MOST_NAMES = 50
MOST_ATTEMPTS = 3
# Any number. Only one fetch program may work, or two would each keep the pace of a source.
ONLY_ONE = 4_021_977
# Reads the folder where the user saved files. It opens no connection.
IMPORT = ("nse_files", "import")
FILE = (collect.SOURCE, collect.FILE)
OLD_DAY = (old_days.SOURCE, old_days.FILE)
# How the table writes "no limit".
EVER = (date(1900, 1, 1), date(2999, 12, 31))
log = logging.getLogger("finbuzz")


class Fetcher:
    def __init__(self, url: str, settings: Settings, web: Outside) -> None:
        self._url, self._settings, self.web = url, settings, web
        self._turns = itertools.count()

    def connect(self) -> psycopg.Connection:
        return psycopg.connect(self._url, autocommit=True, row_factory=dict_row)

    def begin(self, conn: psycopg.Connection) -> None:
        """Says which sources are set up, and takes up what a stopped program left."""
        for source in sources().values():
            missing = ", ".join(source.missing(self._settings))
            conn.execute(
                "INSERT INTO market.source_state (source, missing) VALUES (%s, %s) ON CONFLICT "
                "(source) DO UPDATE SET missing = excluded.missing, updated_at = now()",
                (source.name, missing),
            )
        # A question that stopped the program again and again is given up.
        conn.execute(
            "UPDATE market.requests SET status = 'failed', done_at = now(), reason_code = 'error', "
            "reason = 'Finbuzz stopped each time it read the reply' "
            "WHERE status = 'working' AND attempts >= %s",
            (MOST_ATTEMPTS,),
        )
        conn.execute("UPDATE market.requests SET status = 'queued' WHERE status = 'working'")
        conn.execute(
            "DELETE FROM market.requests WHERE status IN ('done', 'failed') "
            "AND done_at < now() - make_interval(days => %s)",
            (KEEP_DAYS,),
        )

    def beat(self, conn: psycopg.Connection) -> None:
        conn.execute(
            "INSERT INTO market.fetch_beat VALUES (true, now()) "
            "ON CONFLICT (one) DO UPDATE SET at = now()"
        )
        # A reply that may not be kept does not wait for a reader that never comes.
        conn.execute(
            "UPDATE market.requests SET reply = NULL WHERE reply IS NOT NULL "
            "AND done_at < now() - make_interval(mins => %s)",
            (REPLY_MINUTES,),
        )

    def clear(self, conn: psycopg.Connection) -> int:
        """Not part of the daily archive, which the user can turn off: terms hold all the same."""
        collect.clear(conn, self._settings.import_dir, datetime.now(UTC),
                      self._settings.finbuzz_contract_days)  # fmt: skip
        return conn.execute("SELECT market.clear_unkept() AS cleared").fetchone()["cleared"]

    def one(self, conn: psycopg.Connection) -> bool:
        """Answers one request. False when there is none.

        What a person waits for goes before what the daily pass collects.
        The oldest and the newest take turns, so a small question does not stand behind the
        hundreds of a whole index, and no question waits for ever.
        """
        order = "id DESC" if next(self._turns) % 2 else "id"
        row = conn.execute(
            "UPDATE market.requests r SET status = 'working', attempts = attempts + 1 "
            f"WHERE id = (SELECT id FROM market.requests WHERE status = 'queued' "
            f"ORDER BY daily, {order} "
            "FOR UPDATE SKIP LOCKED LIMIT 1) "
            "RETURNING r.*, (SELECT max(isin) FROM market.instruments i "
            "WHERE i.market = r.market AND i.symbol = r.key) AS isin, "
            "(SELECT name FROM market.instruments i WHERE i.market = r.market AND i.symbol = r.key "
            "ORDER BY name = symbol, source <> 'nse_files' LIMIT 1) AS name"
        ).fetchone()
        if row is None:
            return False
        try:
            self._answer(conn, row)
        except Problem as problem:
            self._failed(conn, row, problem)
        except Exception:
            # Only a lost database stops the program. All else is about this one reply.
            if conn.broken or conn.closed:
                raise
            # Our own fault. The run gets a plain gap; the log gets the place.
            log.exception("a request to %s failed", row["source"])
            self._failed(conn, row, Problem("error", "Finbuzz could not read the reply"))
        conn.execute(f"NOTIFY {READY}")
        return True

    def _answer(self, conn: psycopg.Connection, row: dict) -> None:
        source = self._usable(conn, row)
        ask = Ask(
            row["source"], row["dataset"], row["market"], row["key"], _day(row["start_day"]),
            _day(row["end_day"]), row["isin"] or "", row["name"] or "",
        )  # fmt: skip
        if (ask.source, ask.dataset) in (IMPORT, FILE, OLD_DAY):
            folder = self._settings.import_dir
            if (ask.source, ask.dataset) == FILE:
                rows = collect.answer(conn, self.web, folder, ask.key, ask.start or date.today())
                _went_well(conn, source.name)
            elif ask.source == old_days.SOURCE:
                rows = old_days.answer(conn, self.web, ask.key, ask.start or date.today())
                _went_well(conn, source.name)
            else:
                rows = take_in(conn, folder)
            conn.execute(
                "UPDATE market.requests SET status = 'done', done_at = now(), rows = %s "
                "WHERE id = %s",
                (rows, row["id"]),
            )
            return
        if ask.dataset == canaries.CHECK:
            self._check(conn, source, row["id"])
            return
        begun = datetime.now(UTC)
        found = adapters()[ask.source, ask.dataset](ask, self.web)
        found = tagging.tagged(conn, source.name, found)
        if found.as_given:
            found = self._real_prices(conn, ask, found)
        # A null character would stop the database.
        told = json.dumps(storable(found.model_dump(mode="json")))
        digest = hashlib.sha256(told.encode()).hexdigest()[:16]
        with conn.transaction():
            rows = keep(conn, source.name, found) if source.stored else found.rows
            if source.stored:
                _covers(conn, ask, _known_to(ask, found, begun))
            conn.execute(
                "UPDATE market.requests SET status = 'done', done_at = now(), rows = %s, "
                "hash = %s, reply = %s::jsonb, names = %s WHERE id = %s",
                (rows, digest, None if source.stored else told, _names(found), row["id"]),
            )
            _went_well(conn, source.name)

    def _check(self, conn: psycopg.Connection, source: Source, request: int) -> None:
        """Nothing of the reply is kept, only whether it is what was agreed."""
        ask = canaries.question(source.name)
        try:
            said = canaries.judge(source.name, adapters()[ask.source, ask.dataset](ask, self.web))
        except Problem as problem:
            _checked(conn, source.name, problem.reason)
            raise
        with conn.transaction():
            _checked(conn, source.name, said)
            conn.execute(
                "UPDATE market.requests SET status = 'done', done_at = now(), rows = 1 "
                "WHERE id = %s",
                (request,),
            )
            _went_well(conn, source.name)

    def _usable(self, conn: psycopg.Connection, row: dict) -> Source:
        source = sources().get(row["source"])
        known = {*adapters(), IMPORT, FILE, OLD_DAY, *((s, canaries.CHECK) for s in canaries.ALL)}
        if source is None or source.unused or (row["source"], row["dataset"]) not in known:
            raise Problem("no_source", "there is no such source")
        if missing := source.missing(self._settings):
            raise Problem("no_key", f"it needs {', '.join(missing)} in .env")
        if source.ask_first and not row["chosen"]:
            raise Problem("switched_off", "it is off until you switch it on")
        state = conn.execute(
            "SELECT problem FROM market.source_state WHERE source = %s AND rests_until > now()",
            (source.name,),
        ).fetchone()
        if state:
            raise Problem("resting", f"it rests after a problem: {state['problem']}")
        return source

    def _real_prices(self, conn: psycopg.Connection, ask: Ask, found: Found) -> Found:
        """The source does not say whether it corrects old prices. All splits up to now must be
        known to work it out; if not, the prices are marked, or refused when they would be kept."""
        bars = [r.bar for r in found.prices]
        told = reading.covered(conn, SPLITS_FROM, "prices", ask.market, [ask.key]).get(ask.key)
        real = None
        if ask.key in INDICES:
            real = bars
        elif told and bars and told.first <= bars[0].day and told.up_to >= bars[-1].day:
            acts = reading.actions(conn, ask.market, [ask.key], date.max, SPLITS_FROM)
            shares = [a for a in acts.get(ask.key, []) if a["kind"] in reading.SHARES]
            if not any(a["note"] for a in shares):
                real = as_raw(bars, [(a["ex_day"], a["value"]) for a in shares])
        if real is None:
            if sources()[ask.source].stored:
                raise Problem(
                    "unsure", "it does not say whether it corrected old prices for splits, and the "
                    "splits are not known well enough to work it out",
                )  # fmt: skip
            return found
        rows = [r.model_copy(update={"bar": b}) for r, b in zip(found.prices, real, strict=True)]
        return found.model_copy(update={"prices": rows, "as_given": False})

    def _failed(self, conn: psycopg.Connection, row: dict, problem: Problem) -> None:
        conn.execute(
            "UPDATE market.requests SET status = 'failed', done_at = now(), reason_code = %s, "
            "reason = %s WHERE id = %s",
            (problem.code, _words(problem.reason), row["id"]),
        )
        if not problem.counts:
            return
        # Each further failure doubles the rest.
        conn.execute(
            "UPDATE market.source_state SET failures = failures + 1, problem = %(why)s, "
            "last_failed = now(), updated_at = now(), rests_until = CASE "
            "WHEN %(rest)s > 0 THEN now() + make_interval(secs => %(rest)s) "
            "WHEN failures + 1 >= %(most)s THEN now() + make_interval(secs => "
            "least(%(longest)s, %(first)s * 2 ^ least(failures + 1 - %(most)s, 10))) "
            "END WHERE source = %(source)s",
            {"why": _words(problem.reason), "rest": float(problem.rest), "most": MOST_FAILURES,
             "first": FIRST_REST, "longest": LONGEST_REST, "source": row["source"]},
        )  # fmt: skip
        if problem.code in old_days.REFUSALS:
            # The exchange has two sources on one host. What one is told holds for the other.
            conn.execute(
                "UPDATE market.source_state SET rests_until = greatest(rests_until, "
                "now() + make_interval(secs => %s)), problem = %s, updated_at = now() "
                "WHERE source = ANY(%s)",
                (float(problem.rest), _words(problem.reason),
                 [n for n in neighbours(row["source"]) if n != row["source"]]),
            )  # fmt: skip


def _words(text: str) -> str:
    return str(storable(text))[:500]


def _known_to(ask: Ask, found: Found, begun: datetime) -> date:
    """Prices that end early say nothing about a split after their last day."""
    day = date.today() if ask.market == "" else over(ask.market, begun)
    if ask.dataset != "prices":
        return day
    return min(day, max((r.bar.day for r in found.prices), default=day))


def _covers(conn: psycopg.Connection, ask: Ask, up_to: date) -> None:
    """Two answers that touch are one period. After a hole only the newer one counts."""
    if ask.dataset == "search":
        return
    conn.execute(
        "INSERT INTO market.coverage AS held (source, dataset, market, key, first_day, up_to) "
        "VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT (source, dataset, market, key) DO UPDATE SET "
        "first_day = CASE WHEN excluded.first_day <= held.up_to + 1 "
        "THEN least(held.first_day, excluded.first_day) ELSE excluded.first_day END, "
        "up_to = greatest(held.up_to, excluded.up_to)",
        (ask.source, ask.dataset, ask.market, ask.key, ask.start or EVER[0], up_to),
    )


def _went_well(conn: psycopg.Connection, source: str) -> None:
    conn.execute(
        "UPDATE market.source_state SET failures = 0, rests_until = NULL, problem = '', "
        "last_ok = now(), updated_at = now() WHERE source = %s",
        (source,),
    )


def _checked(conn: psycopg.Connection, source: str, said: str) -> None:
    conn.execute(
        "UPDATE market.source_state SET checked_at = now(), check_result = %s WHERE source = %s",
        (_words(said), source),
    )


def _names(found: Found) -> list[str]:
    return [f"{i.market}:{i.symbol}" for i in found.instruments[:MOST_NAMES]]


def _day(day: date) -> date | None:
    return day if EVER[0] < day < EVER[1] else None


def alone(conn: psycopg.Connection) -> bool:
    """Held until this connection ends, also when the program is killed."""
    return conn.execute("SELECT pg_try_advisory_lock(%s) AS mine", (ONLY_ONE,)).fetchone()["mine"]


def run_forever(settings: Settings) -> None:
    clean_logs()
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    adapters()
    block_outside(hosts=set(hosts()))
    web = Outside(settings)
    fetcher = Fetcher(settings.fetcher_url, settings, web)
    with fetcher.connect() as conn:
        while not alone(conn):
            log.warning("another fetch program is at work; this one waits")
            if stop.wait(LOOK_SECONDS * 5):
                os._exit(0)
        fetcher.begin(conn)
        crew = [
            threading.Thread(target=_work, args=(fetcher, stop), daemon=True)
            for _ in range(WORKERS)
        ]
        for one in crew:
            one.start()
        parent, clear_at = os.getppid(), 0.0
        while not stop.is_set() and os.getppid() == parent and all(c.is_alive() for c in crew):
            fetcher.beat(conn)
            if time.monotonic() >= clear_at:
                clear_at = time.monotonic() + CLEAR_SECONDS
                fetcher.clear(conn)
            if settings.finbuzz_daily_archive:
                put = daily.run_if_due(conn, datetime.now(UTC))
                if collect.run_if_due(conn, datetime.now(UTC)) or put:
                    conn.execute(f"NOTIFY {WANTED}")
            # Not part of the daily archive: a person started it, and it waits for all others.
            if old_days.run_if_due(conn, datetime.now(UTC)):
                conn.execute(f"NOTIFY {WANTED}")
            stop.wait(LOOK_SECONDS)
    # In the middle of a request: it is still open and is taken up at the next start.
    os._exit(0 if stop.is_set() else 1)


def _work(fetcher: Fetcher, stop: threading.Event) -> None:
    try:
        with fetcher.connect() as conn:
            conn.execute(f"LISTEN {WANTED}")
            while not stop.is_set():
                while fetcher.one(conn):
                    pass
                for _ in conn.notifies(timeout=LOOK_SECONDS, stop_after=1):
                    pass
    except psycopg.Error as error:
        log.error("the fetch program lost the database: %s", error)
