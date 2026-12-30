"""What only you can know, asked once and kept with its day. It is your word, never checked."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Literal

import psycopg
from psycopg.types.json import Jsonb
from pydantic import Field

from finbuzz.services.kit import Answer, CannotDo, Context, Given, Table, capability, plain
from finbuzz.services.risk.common import MARKET, SERVICE, Market
from finbuzz.services.risk.rates import Broker, fits_market
from finbuzz.services.saving import TYPED, ask_first, local_day, save

JOURNAL_DAYS = 30
"""After so many days "all my trades are in this journal" is asked again."""
Posture = Literal["NEW_ENTRY_ALLOWED", "REDUCE_ONLY", "CASH_PRIORITY"]
STRICTER = ("NEW_ENTRY_ALLOWED", "REDUCE_ONLY", "CASH_PRIORITY")
SAYS = {
    "broker": "Your broker's charges",
    "posture": "The market posture of today",
    "journal_complete": "All your trades are in this journal",
    "first_trade": "You had no other open trades and no loss this month",
}


@dataclass(frozen=True)
class Words:
    """What still counts today, and the day each was said."""

    broker: Broker | None = None
    posture: str | None = None
    journal_complete: bool = False
    first_trade: bool = False
    said: tuple[tuple[str, date], ...] = ()

    def on(self, kind: str) -> date | None:
        return dict(self.said).get(kind)


def counts(kind: str, said: date, today: date) -> bool:
    """Whether a word of that day still counts. One from a later day means a wrong clock."""
    if said > today:
        return False
    if kind == "posture":
        return said == today
    if kind == "journal_complete":
        return (today - said).days <= JOURNAL_DAYS
    # The longest loss limit is that of the month, so the word covers the month it was said in.
    return kind != "first_trade" or (said.year, said.month) == (today.year, today.month)


def read(conn: psycopg.Connection, market: str, today: date) -> Words:
    rows = conn.execute(
        "SELECT DISTINCT ON (kind) kind, value, day, made_from FROM risk_words WHERE market = %s "
        "ORDER BY kind, id DESC",
        (market,),
    ).fetchall()
    held = {r["kind"]: r for r in rows if r["value"] and counts(r["kind"], r["day"], today)}
    broker, posture = held.get("broker"), held.get("posture")
    return Words(
        Broker.model_validate(broker["value"]) if broker else None,
        posture["value"] if posture else None, "journal_complete" in held, "first_trade" in held,
        tuple((kind, r["day"]) for kind, r in held.items()),
    )  # fmt: skip


def _put(conn: psycopg.Connection, key: str, market: str, said: dict, day: date) -> dict:
    for kind, value in said.items():
        conn.execute(
            "INSERT INTO risk_words (tenant_id, key, market, kind, value, day) "
            "VALUES (current_tenant(), %s, %s, %s, %s, %s) "
            "ON CONFLICT (tenant_id, key, kind) DO NOTHING",
            (key, market, kind, Jsonb(plain(value)), day),
        )
    return {"said": list(said), "day": day}


class Told(Given):
    broker: Broker | None = Field(
        None,
        description="Your broker's charges. Left empty, what you said before stays",
        json_schema_extra={"yours": ""},  # Filled in from there it would be said again today.
    )
    posture: Posture | None = Field(
        None, description="Result of the market posture check. It counts today only"
    )
    journal_complete: bool | None = Field(
        None,
        description="Yes: every share and trade you hold in this market is in this journal. "
        "Asked again after 30 days",
    )
    first_trade: bool | None = Field(
        None,
        description="Only before your first trade here. Yes: you have no other open trades and "
        "made no loss this month",
    )
    market: Market = MARKET


def _ask_if_looser(ctx: Context, market: str, posture: str, day: date) -> None:
    """An older page may still hold what was right this morning."""

    def look(other: Context) -> tuple[dict[str, str], str]:
        with other.space() as conn:
            now = read(conn, market, day).posture
        if now is None or STRICTER.index(posture) >= STRICTER.index(now):
            return {}, ""
        then, new = (p.replace("_", " ").lower() for p in (now, posture))
        said = f"You said {then} today, and {new} lets more through"
        return {said: said}, ""

    ask_first(ctx, "posture", look)


@capability(
    id="risk.say_once", service=SERVICE, title="Say it once",
    does="Keeps what only you can know, so that the check before a trade need not ask each time",
    writes=True, private=True, example={"broker": {"flat": 20, "depository": 15}},
)  # fmt: skip
def say_once(ctx: Context, given: Told) -> Answer:
    said = {k: v for k, v in given.model_dump(exclude={"market"}).items() if v is not None}
    if not said:
        raise CannotDo("say at least one of these things", "nothing_said")
    if given.broker:
        fits_market(given.market, given.broker)
        if not given.broker.told(given.market):
            raise CannotDo("enter the brokerage too; type 0 if your broker takes none", "no_fee")
    day = local_day(given.market)
    if given.posture:
        _ask_if_looser(ctx, given.market, given.posture, day)
    save(ctx, "words", lambda conn, key: _put(conn, key, given.market, said, day), TYPED)
    ctx.own("your own word")
    with ctx.space() as conn:
        now = read(conn, given.market, day)
    return Answer(
        headline="Your word is saved.", tables=[table(now)] if now.said else [],
        notes=["Finbuzz cannot check any of this. The check before a trade shows what it used."],
        data={"said": list(said), "day": day}, market=given.market,
    )  # fmt: skip


def table(words: Words, used: tuple[str, ...] = tuple(SAYS)) -> Table:
    return Table(
        title="Your own word, not checked", columns=["What", "Said on"],
        rows=[[SAYS[kind], day] for kind, day in words.said if kind in used],
    )  # fmt: skip
