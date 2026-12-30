"""How a company is called, and which share somebody means. Only from the lists that are stored
here: nobody outside is asked while a person types."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query

from finbuzz.data import reading
from finbuzz.data.company_names import called
from finbuzz.web.session import ApiUser, Db

router = APIRouter(prefix="/api/names")
MOST_FOUND = 6
MOST_NAMED = 200
FEWEST_LETTERS = 2


@router.get("")
def names(
    user: ApiUser,
    db: Db,
    find: Annotated[str, Query(max_length=60)] = "",
    symbols: Annotated[str, Query(max_length=8000)] = "",
    market: Annotated[str, Query(pattern="^(IN|US)$")] = "IN",
) -> dict:
    """`find`: what was typed, a name or a symbol. `symbols`: names for these, with commas."""
    words = " ".join(find.split())
    with db.shared() as conn:
        if len(words) >= FEWEST_LETTERS:
            keys = [s for _, s in reading.look_up(conn, words, market, MOST_FOUND)]
        else:
            keys = [s for s in symbols.split(",") if s][:MOST_NAMED]
        rows = conn.execute(
            "SELECT symbol, coalesce(max(name) FILTER (WHERE name <> symbol), symbol) AS name, "
            "min(kind) AS kind, bool_or(source <> 'index_history') AS now FROM market.instruments "
            "WHERE market = %s AND symbol = ANY(%s) GROUP BY symbol",
            (market, keys),
        ).fetchall()
    held = {r["symbol"]: r for r in rows}
    named = [
        {"symbol": s, "name": called(s, held[s]["name"]), "kind": held[s]["kind"], "market": market}
        for s in keys if s in held
    ]  # fmt: skip
    return {"names": _likeliest(named, held) if words else named}


def _likeliest(named: list[dict], held: dict[str, dict]) -> list[dict]:
    """A company once, and one that is known only as a past member of an index behind the others:
    HDFC, which became a part of HDFC Bank."""
    once = {n["name"]: n for n in reversed(named)}
    return sorted(
        (n for n in named if once[n["name"]] is n), key=lambda n: not held[n["symbol"]]["now"]
    )
