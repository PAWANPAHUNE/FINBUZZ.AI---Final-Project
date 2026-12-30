"""What you hold, for the services on income, funds, goals and hedges.

It comes from lines you type or from a statement under Files. Saved portfolios join here: one more
source in `read`, and every service below can use them.
"""

from __future__ import annotations

from decimal import Decimal
from uuid import UUID

from pydantic import Field

from finbuzz.services.kit import CannotDo, Context, Given
from finbuzz.services.rows import lines, rows_of
from finbuzz.services.theses.store import Symbol


class Held(Given):
    symbol: Symbol = Field(description="Exchange symbol, such as INFY, or the number of a fund")
    quantity: Decimal = Field(gt=0, le=Decimal("1e12"), description="Shares or units")
    average_cost: Decimal | None = Field(None, ge=0, description="Average price paid for one")
    name: str = Field("", max_length=200, description="Its name, if you like")


HOLDINGS = rows_of(Held, "symbol", "quantity", "average_cost")


def typed(more: str = "") -> object:
    return lines(
        "What you hold, one on each line: symbol, quantity and, if you like, the average price "
        f"you paid, as: INFY, 100, 1450. Or choose a statement{more}"
    )


def statement() -> object:
    return Field(
        None, json_schema_extra={"widget": "file"},
        description="A statement of your holdings, uploaded under Files",
    )  # fmt: skip


def read(ctx: Context, rows: list[Held], file: UUID | None) -> tuple[list[Held], list[str]]:
    """Every holding once, and what the reader has to know. Asks for one of the two."""
    if bool(rows) == bool(file):
        raise CannotDo("type your holdings or choose a statement, and leave the other box empty")
    notes: list[str] = []
    if file:
        rows, notes = _from_file(ctx, file)
    else:
        ctx.own("the holdings you entered")
    return _once(rows), notes


def _once(rows: list[Held]) -> list[Held]:
    """The same share from two brokers becomes one. Its cost is only known when both are."""
    found: dict[str, Held] = {}
    for new in rows:
        if (old := found.get(new.symbol)) is None:
            found[new.symbol] = new
            continue
        quantity, cost = old.quantity + new.quantity, None
        if old.average_cost is not None and new.average_cost is not None:
            paid = old.quantity * old.average_cost + new.quantity * new.average_cost
            cost = paid / quantity
        found[new.symbol] = old.model_copy(update={"quantity": quantity, "average_cost": cost})
    return list(found.values())


def _from_file(ctx: Context, file: UUID) -> tuple[list[Held], list[str]]:
    found = ctx.call("files.holdings", file=str(file)).data
    symbols = {(m["isin"], m["symbol"], m["name"]): m["match"]["symbol"] for m in found["matches"]}
    rows, lost, other = [], 0, 0
    for h in found["holdings"]:
        symbol = symbols[h["isin"], h["symbol"], h["name"]]
        if h["asset_class"] == "derivative" or h["currency"] != "INR":
            other += 1
        elif not symbol:
            lost += 1
        elif Decimal(h["quantity"]) > 0:
            rows.append(Held(symbol=symbol, quantity=h["quantity"], average_cost=h["average_cost"],
                             name=h["name"][:200]))  # fmt: skip
    if not rows:
        raise CannotDo("no holding of this file could be matched with a security. Open the file "
                       "under Files to see why, or type your holdings", "not_matched")  # fmt: skip
    notes = []
    if lost:
        notes.append(f"{lost} holdings of the file could not be matched and are missing here.")
    if other:
        notes.append(f"{other} rows of the file are futures, options or in another currency and "
                     "are left out.")  # fmt: skip
    return rows, notes
