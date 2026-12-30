"""What a person saved, to stand in the boxes where the example's values would be.

Only what is theirs: their trade journal, their saved holdings and their risk limits. Where a
service reads none of these, or nothing is saved, there is nothing here and the example stands,
marked as one. A row that no model may see is not copied into a box, because what stands in a box
counts as typed.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from decimal import Decimal
from uuid import UUID

import psycopg

from finbuzz.core.db import Database
from finbuzz.services.kit import Capability
from finbuzz.services.portfolio import store as portfolios
from finbuzz.services.risk import limits
from finbuzz.services.theses import store as journal
from finbuzz.web import forms

MARKET = "IN"


@dataclass(frozen=True)
class Mine:
    boxes: dict[str, str] = field(default_factory=dict)
    """The text of a box, by its path."""
    whole: bool = False
    """Nothing of the example stays beside these: the answer is about this person only."""
    held: dict[str, str] = field(default_factory=dict)
    """Shares owned, by symbol, for a page where the person picks another share."""
    asks: tuple[str, ...] = ()
    """Boxes that nothing saved fills and that the person must fill: the page shows them."""


def mine(held: Capability, db: Database, tenant_id: UUID) -> Mine:
    reader = READERS.get(held.id)
    if reader is None:
        return Mine()
    with db.space(tenant_id) as conn:
        found = reader(conn)
    if found is None:
        return Mine()
    if not found.whole:
        return found
    # A box of the example that nothing saved fills is left empty.
    shown = forms.fields(held, example=True)
    boxes = _typed_as(_by_path(shown), found.boxes)
    blank = {f["path"]: "" for f in forms.example_boxes(shown)}
    kept = {path: forms.sent_as(f) for path, f in _by_path(shown).items() if path in boxes}
    return Mine({**blank, **{p: kept[p] for p, v in boxes.items() if v is None}, **{
        p: v for p, v in boxes.items() if v is not None
    }}, True, found.held, found.asks)  # fmt: skip


def _typed_as(shown: dict[str, dict], boxes: dict) -> dict:
    """Rows and numbers as the text that a person would type into their box."""
    return {p: v if v is None or isinstance(v, str) else forms.sent_as(forms.filled(shown[p], v))
            for p, v in boxes.items()}  # fmt: skip


def _by_path(shown: list[dict]) -> dict[str, dict]:
    return {f["path"]: f for f in forms.leaves(shown)}


def _plain(value: Decimal) -> str:
    return f"{value.normalize():f}"


def _closed(made_from: Iterable[dict] | None) -> bool:
    return any(not s.get("rights", {}).get("ai_process", True) for s in made_from or ())


def _deals(conn: psycopg.Connection) -> list[dict]:
    """Every purchase and sale of the journal that may stand in a box, shares only."""
    return [d for d in journal.deals(conn, MARKET) if d["point_value"] == 1]


def _side(deal: dict) -> str:
    opens = deal["kind"] in ("opened", "added")
    return "buy" if opens != deal["short"] else "sell"


def _lines(header: str, deals: list[dict]) -> str:
    rows = [",".join([d["symbol"], d["day"].isoformat(), _side(d), _plain(d["quantity"]),
                      _plain(d["price"]), _plain(d["charges"] or Decimal(0))])
            for d in deals]  # fmt: skip
    return "\n".join([header, *rows])


def _tax(conn: psycopg.Connection) -> Mine | None:
    # Selling first is not taxed as a gain on shares, so such trades are not put here.
    deals = [d for d in _deals(conn) if not d["short"]]
    if not deals:
        return None
    if any(_closed(d["made_from"]) for d in deals):
        return Mine({"trades": ""}, whole=True)
    header = "symbol,date,side,quantity,price,charges"
    return Mine({"trades": _lines(header, deals), "year": ""}, whole=True)


def _habits(conn: psycopg.Connection) -> Mine | None:
    held = limits.newest(conn, MARKET)
    boxes: dict[str, str] = {}
    if held:
        boxes = {"account": _plain(held.account), "most_loss": _plain(held.risk_per_trade)}
    deals = _deals(conn)
    if not deals:
        return Mine(boxes) if boxes else None
    closed = any(_closed(d["made_from"]) for d in deals)
    header = "symbol,trade_date,trade_type,quantity,price,charges"
    return Mine({**boxes, "trades": "" if closed else _lines(header, deals)}, whole=True)


def _size(conn: psycopg.Connection) -> Mine | None:
    held = limits.newest(conn, MARKET)
    if held is None:
        return None
    return Mine({"account": _plain(held.account), "risk_percent": _plain(held.risk_per_trade),
                 "most_position": _plain(held.most_position)})  # fmt: skip


def _shares_owned(conn: psycopg.Connection) -> list[tuple[str, Decimal, Decimal]] | None:
    """Symbol, number and worth at what was paid or said, largest first. None: nothing is saved."""
    owned: dict[str, tuple[Decimal, Decimal]] = {}
    saved = [r for r in portfolios.current(conn) if not r["content"].get("plan")]
    for version in saved:
        content = version["content"]
        if _closed(content.get("sources")):
            continue
        for row in content.get("rows", []):
            if row.get("why") or not row.get("symbol") or row.get("kind") in ("fund", "bond"):
                continue
            number = Decimal(str(row["quantity"]))
            price = Decimal(str(row.get("price") or row.get("average_cost") or 0))
            had, worth = owned.get(row["symbol"], (Decimal(0), Decimal(0)))
            owned[row["symbol"]] = had + number, worth + number * price
    found = [(s, n, w) for s, (n, w) in owned.items() if n > 0 and n == int(n)]
    return sorted(found, key=lambda x: (-x[2], x[0])) if saved else None


def _protect(conn: psycopg.Connection) -> Mine | None:
    owned = _shares_owned(conn)
    if owned is None:
        return None
    if not owned:
        return Mine({"symbol": "", "shares": ""}, whole=True)
    symbol, number, _ = owned[0]
    # The last day is a day of the calendar and no statement about the person: it stays.
    return Mine({"symbol": symbol, "shares": _plain(number), "expiry": None}, whole=True,
                held={s: _plain(n) for s, n, _ in owned})  # fmt: skip


def _sell(conn: psycopg.Connection) -> Mine | None:
    """The share with the most money in it, at its average cost. The day it was bought is not saved
    with a holding, so it stays empty: it decides the tax."""
    owned = _shares_owned(conn)
    if not owned:
        return None
    symbol, number, _ = owned[0]
    return Mine({"symbol": symbol, "quantity": _plain(number), "paid": _average(conn, symbol)},
                whole=True, asks=("bought",))  # fmt: skip


def _average(conn: psycopg.Connection, symbol: str) -> str:
    """What was paid for one, over all portfolios. Empty where it is not known of every row."""
    rows = [r for v in portfolios.current(conn)
            if not v["content"].get("plan") and not _closed(v["content"].get("sources"))
            for r in v["content"].get("rows", []) if r.get("symbol") == symbol]  # fmt: skip
    if any(r.get("average_cost") is None for r in rows):
        return ""
    paid = sum(Decimal(str(r["average_cost"])) * Decimal(str(r["quantity"])) for r in rows)
    return _plain(round(paid / sum(Decimal(str(r["quantity"])) for r in rows), 2))


def _own_portfolio(conn: psycopg.Connection) -> str:
    names = [p["name"] for p in portfolios.listed(conn) if not p["plan"]]
    return "Main" if "Main" in names else next(iter(names), "")


def _portfolio(**boxes: str | None) -> Callable[[psycopg.Connection], Mine | None]:
    def read(conn: psycopg.Connection) -> Mine | None:
        name = _own_portfolio(conn)
        return Mine({"portfolio": name, **boxes}, whole=True) if name else None

    return read


def _holding(row: dict) -> dict:
    said = {k: row.get(k) for k in ("symbol", "name", "isin", "quantity", "average_cost", "kind",
                                    "sector", "account")}  # fmt: skip
    if said["symbol"]:  # Name, ISIN and kind then come from the data again, also of a new symbol.
        said |= {"name": "", "isin": "", "kind": None}
    if said["kind"] == "not known":
        said["kind"] = None
    return {k: v for k, v in said.items() if v not in (None, "")}


def _save(conn: psycopg.Connection) -> Mine | None:
    """What is owned now, to be changed. Saving replaces it, so the boxes are filled only when
    they can hold all of it: nothing that a model may not see, no price of the person's own (it
    would get today's day), no account of a statement and nothing that was not read."""
    name = _own_portfolio(conn)
    version = portfolios.newest(conn, name) if name else None
    if version is None:
        return None
    content = version["content"]
    rows = content.get("rows", [])
    lost = any(content.get(k) for k in ("unused", "doubt", "holes")) or any(
        r.get("price") is not None or r.get("account_id") for r in rows
    )
    if lost or _closed(content.get("sources")):
        return None
    lists = {k: content.get(k) or [] for k in ("trades", "income", "targets", "limits")}
    return Mine({"name": name, "holdings": [_holding(r) for r in rows],
                 "cash": str(content.get("cash") or 0), **lists}, whole=True)  # fmt: skip


READERS: dict[str, Callable[[psycopg.Connection], Mine | None]] = {
    "tax.india": _tax,
    "risk.trade_coach": _habits,
    "risk.position_size": _size,
    "options.protect": _protect,
    "portfolio.save": _save,
    "tax.if_i_sell": _sell,
    "portfolio.build": _portfolio(new_money="0"),
    "portfolio.contribute": _portfolio(every=None, times=None),
    "portfolio.rebalance": _portfolio(band=None),
}
