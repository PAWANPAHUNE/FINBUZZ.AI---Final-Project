"""Trade ideas from the first thought to the last sale. Plain functions on one open transaction.

Every change takes a `key`. The same key twice changes nothing, so a repeated run is harmless.
Days are days of the share's own market. History is only added to, never rewritten.
"""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb
from pydantic import AfterValidator, Field, StringConstraints

from finbuzz.services.kit import Given
from finbuzz.services.saving import ZONES
from finbuzz.services.theses import ledger
from finbuzz.services.theses.ledger import (
    ENDED,
    OPEN,
    WAITING,
    Deal,
    Money,
    NotPossible,
)

MOST_LISTED = 500
# The endings Yahoo puts behind Indian shares. INFY.NS and INFY are one share and must count as one.
Symbol = Annotated[
    str,
    StringConstraints(to_upper=True, pattern=r"^[A-Za-z0-9&.^=_-]{1,40}$"),
    AfterValidator(lambda s: s.removesuffix(".NS").removesuffix(".BO") or s),
    Field(json_schema_extra={"shape": "is one exchange symbol without spaces, such as INFY"}),
]
LIVE = "NOT EXISTS (SELECT 1 FROM thesis_events n WHERE n.replaces = e.id)"
"""An event `e` that no correction has replaced."""


class Idea(Given):
    symbol: Symbol = Field(description="Exchange symbol, such as INFY or AAPL")
    statement: str = Field(
        min_length=1, max_length=4000, description="Why this trade should work, in your own words"
    )
    market: Literal["IN", "US"] = Field("IN", description="IN for India, US for the United States")
    kind: str = Field(
        "other", min_length=1, max_length=60,
        description="Type of trade, such as breakout, dividend, results drift or mean reversion",
    )  # fmt: skip
    short: bool = Field(False, description="Tick if you sell first and hope the price falls")
    planned_entry: Money | None = Field(None, description="Price at which you want to enter")
    stop: Money | None = Field(None, description="Price at which you would give up")
    target: Money | None = Field(None, description="Price at which you want to take the profit")
    reasons: list[str] = Field(
        [], max_length=30, description="Reasons for it, one on each line",
        json_schema_extra={"widget": "lines"},
    )  # fmt: skip
    wrong_if: list[str] = Field(
        [], max_length=30, description="What would prove the idea wrong, one on each line",
        json_schema_extra={"widget": "lines"},
    )  # fmt: skip
    point_value: Money = Field(
        Decimal(1),
        description="Money for one point of price: 1 for shares, the lot size for one futures lot",
    )
    review_every: int = Field(30, ge=1, le=730, description="Look again after this many days")
    source: str = Field("", max_length=200, description="Where it came from, such as a screen")
    source_day: date | None = Field(None, description="Day of that screen or report")
    sector: str = Field("", max_length=100, description="Sector of the company")

    def fingerprint(self) -> str:
        """The same idea from the same source on the same day is kept once."""
        same = [
            self.market, self.symbol, self.kind, self.short, self.source, str(self.source_day),
            self.statement,
        ]  # fmt: skip
        return hashlib.sha256(json.dumps(same).encode()).hexdigest()


def _sided(entry: Decimal | None, stop: Decimal | None, target: Decimal | None, short: bool):
    """A stop on the winning side, or a target on the losing side, is a typing mistake."""
    if entry is None:
        return
    sign = -1 if short else 1
    if stop is not None and (entry - stop) * sign <= 0:
        raise NotPossible(f"the stop must be {'above' if short else 'below'} the entry price")
    if target is not None and (target - entry) * sign <= 0:
        raise NotPossible(f"the target must be {'below' if short else 'above'} the entry price")


# Reading

NOT_MEASURED = (
    "*, NULL::numeric AS mae_percent, NULL::numeric AS mfe_percent, NULL::jsonb AS measured"
)
"""For many trades at once: their best and worst prices come from a provider with rights of its
own, so nobody takes them along who does not show them."""


def get(conn: psycopg.Connection, thesis_id: UUID) -> dict:
    row = conn.execute("SELECT * FROM theses WHERE id = %s", (thesis_id,)).fetchone()
    if row is None:
        raise NotPossible("there is no such idea in your journal")
    return row


def made_by(conn: psycopg.Connection, key: str) -> dict | None:
    """The idea that this very change was saved with."""
    return conn.execute(
        "SELECT t.* FROM theses t JOIN thesis_events e ON e.thesis_id = t.id WHERE e.key = %s",
        (key,),
    ).fetchone()


def listing(
    conn: psycopg.Connection, *, statuses: tuple[str, ...] = (), symbol: str = "", kind: str = "",
    market: str = "",
) -> list[dict]:  # fmt: skip
    return conn.execute(
        f"SELECT {NOT_MEASURED} FROM theses WHERE (%(all)s OR status = ANY(%(statuses)s)) "
        "AND (%(symbol)s = '' OR symbol = %(symbol)s) AND (%(kind)s = '' OR kind = %(kind)s) "
        "AND (%(market)s = '' OR market = %(market)s) ORDER BY changed_at DESC LIMIT %(most)s",
        {"all": not statuses, "statuses": list(statuses), "symbol": symbol.upper(), "kind": kind,
         "market": market, "most": MOST_LISTED},
    ).fetchall()  # fmt: skip


def history(conn: psycopg.Connection, thesis_id: UUID) -> list[dict]:
    """What holds now: an entry that was corrected is there only with its new values."""
    return [e for e in full_history(conn, thesis_id) if e["replaced_by"] is None]


def full_history(conn: psycopg.Connection, thesis_id: UUID) -> list[dict]:
    """Every row ever written, a corrected one beside the wrong one it replaced."""
    return conn.execute(
        "SELECT e.*, n.id AS replaced_by FROM thesis_events e "
        "LEFT JOIN thesis_events n ON n.replaces = e.id "
        "WHERE e.thesis_id = %s ORDER BY COALESCE(e.place, e.id), e.id",
        (thesis_id,),
    ).fetchall()


def due(conn: psycopg.Connection, day: date) -> list[dict]:
    return conn.execute(
        f"SELECT {NOT_MEASURED} FROM theses WHERE next_review <= %s AND status <> ALL(%s) "
        "ORDER BY next_review",
        (day, list(ENDED)),
    ).fetchall()


def results(conn: psycopg.Connection, market: str, start: date, end: date) -> list[dict]:
    """Every sale with its profit or loss after charges, oldest first, whatever ended the trade."""
    return conn.execute(
        "SELECT e.*, t.symbol, t.status AS now, t.kind AS sort, "
        "t.made_from AS made_from_trade FROM thesis_events e "
        "JOIN theses t ON t.id = e.thesis_id "
        f"WHERE e.realised IS NOT NULL AND t.market = %s AND e.day BETWEEN %s AND %s AND {LIVE} "
        "ORDER BY e.day, e.at NULLS LAST, e.id",
        (market, start, end),
    ).fetchall()


def deals(conn: psycopg.Connection, market: str) -> list[dict]:
    """Every purchase and sale that holds now, oldest first, with its share."""
    return conn.execute(
        "SELECT e.kind, e.day, e.quantity, e.price, e.charges, t.symbol, t.short, t.point_value, "
        "t.made_from || e.made_from AS made_from FROM thesis_events e "
        "JOIN theses t ON t.id = e.thesis_id "
        f"WHERE e.quantity IS NOT NULL AND e.price IS NOT NULL AND t.market = %s AND {LIVE} "
        "ORDER BY e.day, e.at NULLS LAST, e.id",
        (market,),
    ).fetchall()


def waiting_like(conn: psycopg.Connection, idea: Idea) -> dict | None:
    """The same screen found the same share before, with about the same prices, and that idea still
    waits. A weekly screen would otherwise fill the journal with one share."""
    if not idea.source:
        return None
    rows = conn.execute(
        "SELECT * FROM theses WHERE market = %s AND symbol = %s AND kind = %s AND short = %s "
        "AND about->>'source' = %s AND status = ANY(%s) ORDER BY made_on DESC",
        (idea.market, idea.symbol, idea.kind, idea.short, idea.source, list(WAITING)),
    ).fetchall()
    prices = ("planned_entry", "stop", "target")
    return next((r for r in rows if all(_near(r[p], getattr(idea, p)) for p in prices)), None)


def _near(old: Decimal | None, new: Decimal | None) -> bool:
    """Within a tenth, or none in both. After a bonus or with a new plan it is another idea."""
    if old is None or new is None:
        return old is new
    return abs(new - old) <= old / 10


# Changing


def create(conn: psycopg.Connection, idea: Idea, key: str, made_on: date) -> dict:
    """Saves the idea. If it is there already, gives the saved one with `existed` set."""
    _sided(idea.planned_entry, idea.stop, idea.target, idea.short)
    about = {
        "reasons": idea.reasons, "wrong_if": idea.wrong_if, "source": idea.source,
        "source_day": str(idea.source_day) if idea.source_day else None, "sector": idea.sector,
    }  # fmt: skip
    row = conn.execute(
        "INSERT INTO theses (tenant_id, symbol, market, kind, short, point_value, statement, about,"
        " planned_entry, stop, target, made_on, review_every, next_review, fingerprint) VALUES "
        "(current_tenant(), %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
        "ON CONFLICT (tenant_id, fingerprint) DO NOTHING RETURNING *",
        (idea.symbol, idea.market, idea.kind, idea.short, idea.point_value, idea.statement,
         Jsonb(about), idea.planned_entry, idea.stop, idea.target, made_on, idea.review_every,
         made_on + timedelta(idea.review_every), idea.fingerprint()),
    ).fetchone()  # fmt: skip
    if row is None:
        held = conn.execute(
            "SELECT * FROM theses WHERE fingerprint = %s", (idea.fingerprint(),)
        ).fetchone()
        mine = conn.execute("SELECT 1 FROM thesis_events WHERE key = %s", (key,)).fetchone()
        return {**held, "existed": mine is None}
    _event(conn, row, key, "made", made_on)
    return {**row, "existed": False}


def ready(conn, thesis_id: UUID, key: str, day: date, note: str = "") -> dict:
    row, done = _begin(conn, thesis_id, key)
    if done:
        return row
    if row["status"] != "idea":
        raise NotPossible(f"only a new idea can be marked ready; this one is {_word(row)}")
    return _change(conn, row, key, "ready", day, {"status": "entry_ready"}, note=note)


def open_position(
    conn, thesis_id: UUID, key: str, deal: Deal, today: date, *, past_stop: bool = False,
    about: dict | None = None,
) -> dict:  # fmt: skip
    """The first purchase (or short sale). `past_stop` accepts a fill beyond the planned stop.
    `about`: more to keep with the entry."""
    row, done = _begin(conn, thesis_id, key)
    if done:
        return row
    if row["status"] not in WAITING:
        raise NotPossible(f"this idea is {_word(row)}, so it cannot be opened")
    _dated(conn, row, deal.day, today)
    deal = _timed(row, deal)
    if not past_stop:
        _sided(deal.price, row["stop"], None, row["short"])
    changes = ledger.opened(row, deal, row["stop"])
    details = dict(about or {})
    if row["status"] == "idea":
        details["never_marked_ready"] = True
    if past_stop and row["stop"] is not None:
        details["filled_past_the_stop"] = str(row["stop"])
    if row["stop"] is not None:
        details["stop"] = str(row["stop"])
    return _change(conn, row, key, "opened", deal.day, changes, deal=deal, details=details)


def add(conn, thesis_id: UUID, key: str, deal: Deal, today: date) -> dict:
    """Buying more. The entry becomes the average price."""
    row, done = _begin(conn, thesis_id, key)
    if done:
        return row
    _is_open(row)
    _dated(conn, row, deal.day, today)
    deal = _timed(row, deal)
    return _change(conn, row, key, "added", deal.day, ledger.added(row, deal), deal=deal)


def reduce(
    conn, thesis_id: UUID, key: str, deal: Deal, today: date, *, reason: str = "",
    invalid: bool = False,
) -> dict:  # fmt: skip
    """Selling a part or all. The result is after the charges of both sides."""
    row, done = _begin(conn, thesis_id, key)
    if done:
        return row
    _is_open(row)
    _dated(conn, row, deal.day, today)
    deal = _timed(row, deal)
    kind, changes, gained = ledger.reduced(row, deal, reason, invalid)
    if invalid and kind == "reduced":
        raise NotPossible("an idea is proven wrong only when everything is sold")
    details = {"reason": reason} if reason else {}
    return _change(
        conn, row, key, kind, deal.day, changes, deal=deal, realised=gained, details=details
    )


def invalidate(conn, thesis_id: UUID, key: str, day: date, reason: str) -> dict:
    """Drops an idea that was never bought."""
    row, done = _begin(conn, thesis_id, key)
    if done:
        return row
    if row["status"] in OPEN:
        raise NotPossible("you still hold it. Record the sale, and mark there that it was wrong")
    if row["status"] in ENDED:
        raise NotPossible(f"this idea is already {_word(row)}")
    changes = {
        "status": "invalidated", "closed_on": day, "close_reason": reason, "next_review": None,
    }  # fmt: skip
    return _change(conn, row, key, "invalidated", day, changes, note=reason)


def split(conn, thesis_id: UUID, key: str, day: date, factor: Decimal, today: date) -> dict:
    """A split or bonus. `factor`: shares held after it for one held before."""
    row, done = _begin(conn, thesis_id, key)
    if done:
        return row
    _is_open(row)
    _dated(conn, row, day, today)
    if factor <= 0 or factor == 1:
        raise NotPossible("the number of shares after the split must be above 0 and not 1")
    changes = ledger.divided(row, factor) | {
        name: row[name] / factor for name in ("stop", "target", "planned_entry")
        if row[name] is not None
    }  # fmt: skip
    return _change(conn, row, key, "split", day, changes, details={"factor": str(factor)})


def change_plan(
    conn, thesis_id: UUID, key: str, day: date, *, planned_entry: Decimal | None = None,
    stop: Decimal | None = None, target: Decimal | None = None, note: str = "",
) -> dict:  # fmt: skip
    """New prices for what was given. The old ones stay in the history."""
    row, done = _begin(conn, thesis_id, key)
    if done:
        return row
    if row["status"] in ENDED:
        raise NotPossible(f"this idea is already {_word(row)}")
    given = {"planned_entry": planned_entry, "stop": stop, "target": target}
    changes = {name: value for name, value in given.items() if value is not None}
    if not changes:
        raise NotPossible("give at least one new price")
    if row["status"] in OPEN:
        # A stop above the entry protects a profit, so only the plan before buying is checked.
        if "planned_entry" in changes:
            raise NotPossible("it is already open, so the planned entry no longer matters")
    else:
        new = {**row, **changes}
        _sided(new["planned_entry"], new["stop"], new["target"], row["short"])
    before = {name: str(row[name]) if row[name] is not None else None for name in changes}
    details = {"before": before, "after": {n: str(v) for n, v in changes.items()}}
    return _change(conn, row, key, "changed", day, changes, note=note, details=details)


def review(
    conn, thesis_id: UUID, key: str, day: date, state: Literal["ok", "warn", "review"],
    note: str = "",
) -> dict:  # fmt: skip
    row, done = _begin(conn, thesis_id, key)
    if done:
        return row
    if row["status"] in ENDED:
        raise NotPossible(f"this idea is already {_word(row)}")
    changes = {"review_state": state, "next_review": day + timedelta(row["review_every"])}
    return _change(conn, row, key, "reviewed", day, changes, note=note, details={"state": state})


def write(
    conn, thesis_id: UUID, key: str, day: date, kind: Literal["note", "lessons"], text: str,
    details: dict | None = None,
) -> dict:  # fmt: skip
    """A note at any time. Lessons only after the end; a second lesson is added to the first."""
    row, done = _begin(conn, thesis_id, key)
    if done:
        return row
    changes = {}
    if kind == "lessons":
        if row["status"] not in ENDED:
            raise NotPossible("write the lesson when the trade is over; use a note until then")
        changes = {"lessons": "\n".join(t for t in (row["lessons"], text) if t)}
    return _change(conn, row, key, kind, day, changes, note=text, details=details or {})


def measured(
    conn, thesis_id: UUID, key: str, day: date, worst: float, best: float, about: dict
) -> dict:
    """The worst and best price while held. There is no way to put "nothing" over earlier ones."""
    row, done = _begin(conn, thesis_id, key)
    if done:
        return row
    changes = {
        "mae_percent": round(Decimal(str(worst)), 4), "mfe_percent": round(Decimal(str(best)), 4),
        "measured": about,
    }  # fmt: skip
    return _change(conn, row, key, "measured", day, changes, details=about)


class Correction(Given):
    """New values for one entry. What is left out stays as it was."""

    quantity: Money | None = Field(None, description="Right number of shares or lots")
    price: Money | None = Field(None, description="Right price for one share")
    day: date | None = Field(None, description="Right day of the trade")
    charges: Decimal | None = Field(None, ge=0, le=Decimal("1e9"), description="Right charges")
    at: datetime | None = Field(None, description="Right time at the exchange")
    never_happened: bool = Field(
        False, description="Tick if this trade does not exist, such as one that you typed twice"
    )


def correct(
    conn, thesis_id: UUID, key: str, entry: int, new: Correction, reason: str, today: date
) -> dict:
    """Puts right values in place of a typing mistake and works the whole trade out again.

    Nothing is rewritten: every entry whose values change gets a new row that names the old one.
    """
    row, done = _begin(conn, thesis_id, key)
    if done:
        return row
    events = history(conn, thesis_id)
    old = next((e for e in events if e["id"] == entry), None)
    if old is None or old["quantity"] is None:
        raise NotPossible(
            "no purchase or sale of this idea that still counts has this number. Take it from the "
            "column Entry of its history"
        )
    given = new.model_dump(exclude_none=True, exclude={"never_happened"})
    if new.never_happened == bool(given):
        raise NotPossible("give at least one right value, or say that it never happened")
    deal = None
    if given:
        kept = {n: old[n] for n in ("quantity", "price", "day", "charges", "at")}
        if "day" in given and "at" not in given:
            kept["at"] = None
        deal = _timed(row, Deal(**{**kept, **given}))
        if deal.day > today:
            raise NotPossible("the day of a trade cannot be in the future")
    now, instead = ledger.again(row, events, {entry: deal})
    if now["status"] in OPEN and now["next_review"] is None:
        now["next_review"] = today + timedelta(row["review_every"])
    # Measured from the wrong entry, so it is not known until the next look back.
    changes = {n: now[n] for n in REPLAYED} | {
        "mae_percent": None, "mfe_percent": None, "measured": None,
    }  # fmt: skip
    # The corrected row takes the key itself, so a repeated run finds it.
    for event in sorted((e for e in events if e["id"] in instead), key=lambda e: e["id"] != entry):
        mine = event["id"] == entry
        _event(
            conn, row, key if mine else f"{key}:{event['id']}", day=event["day"],
            deal=deal if mine else ledger._deal(event), note=reason if mine else event["note"],
            details=event["details"] | {"corrected" if mine else "worked_out_again": True},
            replaces=event, **instead[event["id"]],
        )  # fmt: skip
    return _update(conn, row, changes)


REPLAYED = (
    "status", "opened_on", "closed_on", "quantity", "average_entry", "bought",
    "entry_charges_left", "risk_at_open", "realised", "close_reason", "next_review",
)  # fmt: skip


def split_factor(events: list[dict]) -> Decimal:
    """All splits recorded since the purchase, multiplied."""
    factor = Decimal(1)
    for event in events:
        if event["kind"] == "split":
            factor *= Decimal(event["details"]["factor"])
    return factor


def stated_on(events: list[dict]) -> date | None:
    """The day of the statement that a holding was taken over from. Its shares have every split
    up to then in them."""
    opened = next((e for e in events if e["kind"] == "opened"), None)
    day = opened and opened["details"].get("stated_on")
    return date.fromisoformat(day) if day else None


# Shared steps


def _begin(conn, thesis_id: UUID, key: str) -> tuple[dict, bool]:
    """The locked row, and whether this very change was already saved."""
    row = conn.execute("SELECT * FROM theses WHERE id = %s FOR UPDATE", (thesis_id,)).fetchone()
    if row is None:
        raise NotPossible("there is no such idea in your journal")
    done = conn.execute("SELECT 1 FROM thesis_events WHERE key = %s", (key,)).fetchone()
    return row, done is not None


def _change(conn, row: dict, key: str, kind: str, day: date, changes: dict, **event) -> dict:
    new = _update(conn, row, changes)
    _event(conn, new, key, kind, day, **event)
    return new


def _update(conn, row: dict, changes: dict) -> dict:
    values = {n: Jsonb(v) if isinstance(v, dict) else v for n, v in changes.items()}
    parts = [
        sql.SQL("{} = {}").format(sql.Identifier(n), sql.Placeholder(n)) for n in values
    ] + [sql.SQL("changed_at = now()")]  # fmt: skip
    return conn.execute(
        sql.SQL("UPDATE theses SET {} WHERE id = %(thesis)s RETURNING *").format(
            sql.SQL(", ").join(parts)
        ),
        {**values, "thesis": row["id"]},
    ).fetchone()


def _event(
    conn, row: dict, key: str, kind: str, day: date, *, deal: Deal | None = None, note: str = "",
    realised: Decimal | None = None, details: dict | None = None, status: str = "",
    replaces: dict | None = None,
) -> None:  # fmt: skip
    conn.execute(
        "INSERT INTO thesis_events (tenant_id, thesis_id, key, kind, status, day, at, quantity, "
        "price, charges, realised, note, details, replaces, place) "
        "VALUES (current_tenant(), %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
        (row["id"], key, kind, status or row["status"], deal.day if deal else day,
         deal and deal.at, deal and deal.quantity,
         deal and deal.price, deal and deal.charges, realised, note or (deal.note if deal else ""),
         Jsonb(details or {}), replaces and replaces["id"],
         replaces and (replaces["place"] or replaces["id"])),
    )  # fmt: skip


def _dated(conn, row: dict, day: date, today: date) -> None:
    if day > today:
        raise NotPossible("the day of a trade cannot be in the future")
    last = conn.execute(
        "SELECT max(day) AS day FROM thesis_events e WHERE thesis_id = %s "
        f"AND kind IN ('opened', 'added', 'reduced', 'split') AND {LIVE}",
        (row["id"],),
    ).fetchone()["day"]
    if last and day < last:
        raise NotPossible(f"record trades in their order: the last one was on {last:%d %b %Y}")


def _timed(row: dict, deal: Deal) -> Deal:
    """A time without a zone is meant as the market's own time, and must be on the day given."""
    if deal.at is None:
        return deal
    zone = ZONES[row["market"]]
    at = deal.at.astimezone(zone) if deal.at.tzinfo else deal.at.replace(tzinfo=zone)
    if at.date() != deal.day:
        raise NotPossible("the exact time is not on the day of the trade")
    return deal.model_copy(update={"at": at})


def _is_open(row: dict) -> None:
    if row["status"] not in OPEN:
        raise NotPossible(f"this idea is {_word(row)}, so there is nothing to change")


def _word(row: dict) -> str:
    return row["status"].replace("_", " ")
