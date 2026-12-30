"""Whether a saved answer still says all that it could say now, and if not, why.

An answer is out of date when a record of yours that it was made from was changed, when a newer
trading day is over, when it had something missing and data that it asks for came since then, or
when Finbuzz itself has learned to say more for the same values.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from uuid import UUID

import psycopg

from finbuzz.core.db import Database
from finbuzz.core.identity import User
from finbuzz.data import lists, reading
from finbuzz.data.order import settled
from finbuzz.data.symbols import INDICES
from finbuzz.harness import runs
from finbuzz.services.kit import Capability
from finbuzz.services.registry import get
from finbuzz.services.research.common import FILINGS
from finbuzz.services.saving import local_day
from finbuzz.web.days import stated

NOT_OUTSIDE = {"you", "rulebook"}
"""What only these gave is a sum of typed values and rules, and holds on any day."""
FIRST_TIMES = (("yahoo", "prices"), ("yahoo", "figures"), ("index_history", "members"))
LONG_OVER = timedelta(10)
"""An answer about a day so far back when it was made is about the past. No new trading day changes
it. The exchange is never closed for so long."""
NEW_FIGURES = timedelta(30)
"""Companies publish figures once a quarter, on days of their own."""
RECORDS = {
    "portfolio": "SELECT max(at) FROM portfolio_versions",
    "trades": "SELECT greatest((SELECT max(changed_at) FROM theses), "
              "(SELECT max(saved_at) FROM thesis_events))",
    "limits": "SELECT max(at) FROM risk_limits",
    "checks": "SELECT max(at) FROM risk_checks",
    "rules": "SELECT max(at) FROM risk_rules",
    "switch": "SELECT max(at) FROM risk_switch",
    # An ending is read from its run: the replays are closed to the web, which must not see them.
    "practice": "SELECT greatest((SELECT max(at) FROM practice_accounts), "
                "(SELECT max(placed_at) FROM practice_orders), "
                "(SELECT max(made_at) FROM practice_tickets), "
                "(SELECT max(at) FROM practice_days), "
                "(SELECT max(finished_at) FROM runs WHERE ref = 'practice.finish' "
                "AND status = 'done'))",
    "filings": "SELECT max(received_at) FROM documents",
    "notes": "SELECT max(received_at) FROM memory_versions",
    "release days": "SELECT greatest(max(at), max(gone_at)) FROM release_dates",
    "strategies": "SELECT greatest((SELECT max(at) FROM strategies), "
                  "(SELECT max(at) FROM strategy_versions))",
    "skills": "SELECT greatest((SELECT max(at) FROM skills), (SELECT max(at) FROM skills_in_use))",
    "setups": "SELECT max(kept_at) FROM setups",
}  # fmt: skip
"""When each kind of record changed last."""
NAMED = (
    ("saved portfolio", "portfolio"), ("trade journal", "trades"), ("open trades", "trades"),
    ("trade ideas", "trades"), ("limits", "limits"), ("your account and prices", "limits"),
    ("practice account", "practice"), ("checks before trades", "checks"),
    ("your trading rules", "rules"), ("your filings", "filings"),
    ("stop switch", "switch"), ("kill switch", "switch"),
    ("saved filings", "filings"), ("rule documents", "filings"), ("your note", "notes"),
    ("all your notes", "notes"), ("release days", "release days"),
    ("saved strategies", "strategies"), ("your skill", "skills"), ("your decisions", "setups"),
)  # fmt: skip
"""Words in the name that a service gives its source, and the record they stand for. Any other
name of yours, such as "the goals you entered", is something typed for that one answer."""
SAVED_FOR = {
    "research.promises": """
        SELECT greatest(
            (SELECT max(received_at) FROM documents WHERE symbol = %(symbol)s
             AND kind = ANY(%(kinds)s)),
            (SELECT max(made_at) FROM promises WHERE symbol = %(symbol)s),
            (SELECT max(finished_at) FROM runs WHERE kind = 'service' AND status = 'done'
             AND ref = 'research.judge_promise')) AS at""",
    "sectors.ownership": """
        SELECT max(finished_at) AS at FROM runs WHERE kind = 'service' AND status = 'done'
        AND ref = 'sectors.ownership' AND input #>> '{given,symbol}' = %(symbol)s
        AND jsonb_array_length(input #> '{given,quarters}') > 0
        AND NOT starts_with(title, %(example)s)""",
}
"""What you save for one share with another service, and this one then reads."""
BRIEFS = {"market.morning_brief": 1, "market.closing_review": 0}
"""They quote the saved state of the market: how many days before their own day the newest is."""
READ_AGAIN = """
    SELECT max(finished_at) AS at FROM runs WHERE kind = 'service' AND status = 'done'
    AND ref = 'market.regime_daily' AND result->'payload'->'data'->>'day' <= %(symbol)s"""


def day_words(day: date) -> str:
    return f"{day:%a} {day.day} {day:%b %Y}"


@dataclass(frozen=True)
class Now:
    """What the answers of one page are compared with. Read once for all of them."""

    today: date
    open_day: date
    """The last trading day in India whose prices are final."""
    written: Mapping[str, datetime]
    """When each kind of record of yours changed last."""
    files: datetime | None
    """When a file of the exchange was read last."""
    came: Callable[[set[str], set[str]], list[datetime]] = lambda shares, groups: []
    """When data of these shares, and of the members of these indices, was there for the first
    time. The database tells it only of what is asked for by name."""
    saved: Callable[[str, str], datetime | None] = lambda ref, symbol: None
    """When you last saved something for this service and share."""
    us_day: date | None = None
    """The same as `open_day` for the American exchanges."""


def look(db: Database, user: User, now: datetime | None = None) -> Now:
    now = now or datetime.now(UTC)
    today = local_day("IN", now)
    with db.space(user.tenant_id) as conn:
        rows = conn.execute(
            " UNION ALL ".join(f"SELECT '{n}' AS name, ({q}) AS at" for n, q in RECORDS.items())
        ).fetchall()
    written = {r["name"]: r["at"] for r in rows if r["at"]}
    with db.shared() as conn:
        open_day = lists.last_open(conn, "IN", settled("IN", today, now)[0])
        us_day = lists.last_open(conn, "US", settled("US", local_day("US", now), now)[0])
        files = _newest(conn, (
            "SELECT max(at) AS at FROM market.files WHERE status = 'read'",
            "SELECT max(at) AS at FROM market.old_files WHERE status = 'read'",
        ))  # fmt: skip

    def came(shares: set[str], groups: set[str]) -> list[datetime]:
        with db.shared() as conn:
            for index in groups:
                rows = reading.members(conn, "index_history", index, today)
                shares = shares | {r["symbol"] for r in rows}
            return [one.since for source, dataset in FIRST_TIMES
                    for one in reading.covered(conn, source, dataset, "IN",
                                               sorted(shares | groups)).values()]  # fmt: skip

    def saved(ref: str, symbol: str) -> datetime | None:
        with db.space(user.tenant_id) as conn:
            row = conn.execute(
                READ_AGAIN if ref in BRIEFS else SAVED_FOR[ref],
                {"symbol": symbol, "kinds": list(FILINGS), "example": runs.EXAMPLE},
            ).fetchone()
        return row["at"] if row else None

    return Now(today, open_day, written, files, came, saved, us_day)


def _newest(conn: psycopg.Connection, asked: Iterable[str]) -> datetime | None:
    found = [conn.execute(q).fetchone()["at"] for q in asked]  # type: ignore[index]
    return max((at for at in found if at), default=None)


def read(db: Database, user: User, run_id: UUID) -> dict | None:
    """The run as a page shows it: with whether its answer still holds."""
    found = runs.read(db, user, run_id)
    if found is None:
        return None
    over = found["kind"] == "service" and found["finished_at"]
    return {**found, "outdated": outdated(found, look(db, user)) if over else None}


def outdated(run: dict, now: Now, day_typed: bool = False) -> dict | None:
    """`run`: a finished one of a service, with its result. None: it holds. `day_typed`: the day
    in it was asked for, and not just the day on which a schedule ran."""
    held, result, made = get(run["ref"] or ""), run["result"] or {}, run["finished_at"]
    if run["kind"] != "service" or run["status"] != "done" or held is None or made is None:
        return None
    given = (run["input"] or {}).get("given") or {}
    changed = _changed(run["ref"], given, result, held, now, made)
    if changed:
        return _said("your_records", "A record of yours that belongs to this changed after it",
                     changed)  # fmt: skip
    day = ((result.get("payload") or {}).get("data") or {}).get("day")
    if run["ref"] in BRIEFS and day:
        upto = str(date.fromisoformat(str(day)[:10]) - timedelta(BRIEFS[run["ref"]]))
        if _after(again := now.saved(run["ref"], upto), made):
            return _said("newer_regime", "The state of the market was worked out again after this",
                         again)  # fmt: skip
    if held.remade and made < held.remade:
        return _said("new_way", "Finbuzz works this out more fully now than it did then",
                     held.remade)  # fmt: skip
    if (ends := given.get("expiry")) and date.fromisoformat(str(ends)[:10]) < now.today:
        return _said("new_day", "The last day it was about is over", None)
    asked_for = given.get("on") and date.fromisoformat(str(given["on"])[:10])
    if asked_for and asked_for < (now.today if day_typed else local_day("IN", made)):
        # It was asked about a day of the past, and that day does not change.
        return None
    if why := _day_over(result, made, now):
        return _said("new_day", why, None)
    sources = result.get("sources") or []
    if result.get("status") == "ok" or (sources and _outside(sources) == set()):
        return None
    if _after(now.files, made):
        return _said("more_data", "Something was missing here, and newer files of the exchange "
                     "came after it", now.files)  # fmt: skip
    if came := _came(given, sources, now, made):
        return _said("more_data", "Something was missing here, and more data came after it", came)
    return None


def _changed(
    ref: str, given: dict, result: dict, held: Capability, now: Now, made: datetime
) -> datetime | None:
    """When a record that this answer was made from changed, if that was after it."""
    names = records_of(result.get("sources") or [])
    if not result.get("payload") and held.private and not names:
        # Nobody wrote down what it looked for, so it may have been any of these.
        names = {"portfolio", "trades", "limits", "practice", "notes"}
    moments = [now.written.get(n) for n in names]
    if ref in SAVED_FOR and not given.get("quarters"):
        moments.append(now.saved(ref, str(given.get("symbol", ""))))
    return max((at for at in moments if at and at > made), default=None)


def records_of(sources: Sequence[dict]) -> set[str]:
    yours = [str(s.get("dataset", "")) for s in sources if s.get("provider") == "you"]
    return {record for words, record in NAMED if any(words in name for name in yours)}


def _outside(sources: Sequence[dict]) -> set[str]:
    """Those that a new day changes. Where nothing was found, another day may find something."""
    if any("nothing was found" in str(s.get("dataset", "")) for s in sources):
        return {"nothing"}
    return {name for s in sources for name in _providers(s)} - NOT_OUTSIDE


def _day_over(result: dict, made: datetime, now: Now) -> str:
    """Why the day of this answer is over, or ""."""
    sources = result.get("sources") or []
    if sources and not _outside(sources) and not records_of(sources):
        return ""
    made_on, stands = local_day("IN", made), stated(result.get("as_of") or made)
    if stands >= made_on:
        # It speaks of the day on which it was made.
        return f"This is of {day_words(stands)}, and that day is over" if now.today > stands else ""
    is_us = result.get("market") == "US" and now.us_day
    last = now.us_day if is_us else now.open_day
    if made_on - stands > LONG_OVER and result.get("status") != "stale":
        kinds = {str(s.get("dataset", "")).partition(":")[0] for s in sources}
        if {"figures", "prices"} <= kinds and last and last > made_on:
            # Its day is that of the oldest part, but the prices in it were of the day it was made.
            return (f"This was worked out on {day_words(made_on)}, and a newer trading day is "
                    f"over: {day_words(last)}")  # fmt: skip
        if "figures" in kinds and now.today - made_on > NEW_FIGURES:
            return (f"This was worked out on {day_words(made_on)}, and companies may have "
                    "published newer figures since")  # fmt: skip
        return ""
    if last and stands < last:
        return f"This is of {day_words(stands)}, and a newer trading day is over: {day_words(last)}"
    return ""


def _said(code: str, why: str, since: datetime | None) -> dict:
    return {"code": code, "why": f"{why}.", "since": since}


def _after(moment: datetime | None, made: datetime) -> bool:
    return moment is not None and moment > made


def _providers(source: dict) -> list[str]:
    return [p.strip() for p in str(source.get("provider", "")).split(",")]


def _came(given: dict, sources: Sequence[dict], now: Now, made: datetime) -> datetime | None:
    """New data about the shares and indices of this answer. An answer about no share in
    particular is about the market, so every index counts. A share that you looked at elsewhere is
    no reason to work a whole market out again."""
    names = (str(s.get("dataset", "")) for s in sources)
    used = {n.split(":")[1].split(" ")[0] for n in names if n.startswith("members:")}
    shares = {*_names(given.get("symbol")), *_names(given.get("symbols"))}
    groups = used | _names(given.get("index"))
    found = now.came(shares or set(INDICES), groups)
    return max((at for at in found if at > made), default=None)


def _names(value: object) -> set[str]:
    every = [value] if isinstance(value, str) else value if isinstance(value, list) else []
    return {str(v).upper() for v in every if v}
