"""One or all saved portfolios with their values now. Every later step starts from this.

What was not matched or has no price stays in it and is never left out of a sum without a word.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import Decimal
from typing import Any

from finbuzz.data.contracts import BY_UNIT, DataGap
from finbuzz.files import accounts
from finbuzz.files.private import in_own_words, name_key, shortened
from finbuzz.services.kit import CannotDo, Context, Fact
from finbuzz.services.portfolio import renamed, shares_since, store
from finbuzz.services.portfolio.content import Draft, Limit, Row, Target, Unused
from finbuzz.services.portfolio.looked import look
from finbuzz.services.saving import local_day

ALL = "all portfolios together"
EVERY = "*"
"""What a form sends for all portfolios. No portfolio can have this name."""
NO_ACCOUNT = "not named"
ONE_ACCOUNT = (
    "Only this account is counted. The money and the limits belong to the whole portfolio, so they "
    "are left out."
)
THEN = "Holdings and prices are those of that day. The names of the sectors are those of today."
GONE, LATE = "was deleted before that day", "had no holdings yet on that day"
AS_TRADED = "as traded, not corrected for splits"
ZERO, HUNDRED = Decimal(0), Decimal(100)


@dataclass(frozen=True)
class Position:
    """One security, from however many accounts. A lost row is a position of its own."""

    key: str
    symbol: str
    name: str
    kind: str
    quantity: Decimal
    price: Decimal | None = None
    price_day: date | None = None
    live: bool = False
    """The price comes from the market data and not from a person or a statement."""
    average_cost: Decimal | None = None
    accounts: tuple[str, ...] = ()
    sector: str = ""
    industry: str = ""
    said: str = ""
    """The sector as the person or the statement names it."""
    proven: bool = True
    """The data says what kind of security it is."""
    indexes: tuple[str, ...] = ()
    basis: str = ""
    """Source and day of the sector and industry."""
    why: str = ""
    """Why it was not matched."""

    @property
    def value(self) -> Decimal | None:
        return None if self.price is None else self.quantity * self.price

    @property
    def tradable(self) -> bool:
        """Whole shares with a market price: only these may be bought or sold in a plan."""
        whole = self.quantity == self.quantity.to_integral_value()
        return self.live and not self.why and whole and self.kind in BY_UNIT


@dataclass(frozen=True)
class Book:
    market: str
    positions: tuple[Position, ...] = ()
    cash: Decimal = ZERO
    names: tuple[str, ...] = ()
    drafts: tuple[Draft, ...] = ()
    versions: Mapping[str, int] = field(default_factory=dict)
    limits: tuple[Limit, ...] = ()
    targets: tuple[Target, ...] = ()
    unused: tuple[Unused, ...] = ()
    doubt: str = ""
    holes: str = ""
    """Why rows of a statement may be missing here altogether, as a code."""
    strangers: frozenset[str] = frozenset()
    """Symbols of your limits that nobody knows."""
    as_of: date | None = None
    notes: tuple[str, ...] = ()
    each: tuple[Book, ...] = ()
    """The portfolios one by one, when this is all of them. Limits and targets belong to one."""
    counted: Mapping[str, date] = field(default_factory=dict)
    """The day that the holdings of each version are of."""
    account: str = ""
    """Only this account of it. Its money and its limits belong to the whole."""
    on: date | None = None
    """An earlier day that was asked for. Empty means now."""
    moved: str = ""
    """Why the numbers of shares may not be right any more, as a code."""
    unsure_count: frozenset[str] = frozenset()
    """Shares of which nobody knows whether they had a split or bonus since the count."""
    unknown_count: frozenset[str] = frozenset()
    """Those that had one, and nobody knows how many there are now. Nothing is worked out from
    their number."""

    @property
    def title(self) -> str:
        name = self.names[0] if len(self.names) == 1 else ALL
        return f"{name}, account {in_own_words(self.account)}" if self.account else name

    @property
    def used(self) -> list[Fact]:
        """Which saved versions this is made from. Nothing was saved when it starts from money."""
        if not self.versions:
            return []
        said = []
        for (name, version), held in zip(self.versions.items(), self.drafts, strict=True):
            day = f"{self.counted[name]:%d %b %Y}"
            day = f"counted on {day}" if held.as_of else \
                f"saved on {day}, does not say of which day it is"  # fmt: skip
            said.append(f"{name}, version {version}, {day}")
        only = f"; only account {in_own_words(self.account)}" if self.account else ""
        return [Fact(label="Saved portfolio used", value="; ".join(said) + only)]

    @property
    def unvalued(self) -> list[Position]:
        return [p for p in self.positions if p.value is None]

    @property
    def lost(self) -> list[Position]:
        return [p for p in self.positions if p.why]

    @property
    def known(self) -> Decimal:
        """Money in everything that has a value, and cash."""
        return self.cash + sum((p.value for p in self.positions if p.value is not None), ZERO)

    @property
    def total(self) -> Decimal | None:
        """Nothing when one value is missing: a percent of a part would look like a whole one."""
        return None if self.unvalued else self.known

    def percent(self, value: Decimal | None) -> Decimal | None:
        return None if value is None or not self.total else HUNDRED * value / self.total

    def by_symbol(self) -> dict[str, Position]:
        return {p.symbol: p for p in self.positions if not p.why}

    def holding(
        self, quantities: Mapping[str, Decimal], cash: Decimal, *, keep_empty: bool = False
    ) -> Book:  # fmt: skip
        """The same book with other numbers of shares. Nothing else in it changes."""
        kept = [replace(p, quantity=quantities.get(p.key, p.quantity)) for p in self.positions]
        held = tuple(p for p in kept if keep_empty or p.quantity > 0)
        return replace(self, positions=held, cash=cash)

    @property
    def unsure(self) -> str:
        """Why this may not be everything, as a code."""
        if self.lost:
            return "not_matched"
        if self.unvalued:
            unknown = all(p.symbol in self.unsure_count for p in self.unvalued)
            return shares_since.UNSURE if unknown else "no_price"
        if self.doubt or self.moved:
            return self.doubt or self.moved
        return "" if all(p.live for p in self.positions) else "typed_price"


def load(
    ctx: Context, name: str = "", extra: Iterable[str] = (), limits: Iterable[Limit] = (), *,
    account: str = "", on: date | None = None, typed: Iterable[str] = (),
) -> Book:  # fmt: skip
    """`name` empty takes all portfolios. `extra` adds shares that are not held, with zero.
    `limits` are entered ones, whose symbols are looked up. `account` leaves the other accounts
    out. `on` is an earlier day: the version that counted then, at the prices of then. `typed` are
    other symbols that the caller compares with those in it, such as shares to keep."""
    limits = list(limits)
    rows, missing = _saved(ctx, name, on)
    drafts = [Draft.model_validate(r["content"]) for r in rows]
    markets = {d.market for d in drafts}
    if len(markets) > 1:
        raise CannotDo("these portfolios are in two currencies; choose one of them", "two_markets")
    for held in drafts:
        ctx.take_over(held.sources, [])
    ctx.own("your saved portfolios")
    market, extra = markets.pop(), [s.upper() for s in extra]
    if on and on > local_day(market):
        raise CannotDo("this day is in the future", "bad_day")
    drafts = _spelt(drafts)
    chosen: set = set()
    if account:
        account, drafts = _only(account, rows, drafts)
        chosen = {accounts.who(r.account, r.account_id) for d in drafts for r in d.rows}
    mine = _typed(extra, limits, typed)
    new = renamed.names(ctx, mine.union(*map(renamed.named_in, drafts)), market)
    renamed.refuse(mine, new)
    drafts = [renamed.today(d, new) for d in drafts]
    asked = sorted({r.symbol for d in drafts for r in d.rows if r.symbol and not r.why}
                   | set(extra))  # fmt: skip
    found = ctx.step("prices", lambda: look(ctx, asked, market, on)) if asked else {}
    since = shares_since.correct(ctx, drafts, [r["counted"] for r in rows], found, market, on)
    if since.cut and (account or name and name != EVERY) and not drafts[0].plan:
        since = _with_the_rest(ctx, since, rows, drafts, found, chosen, on)
    drafts, notes = since.drafts, [*since.notes, *renamed.said(new)]
    # Without the number of shares of today a price of today makes no value.
    found = {s: v | {"price": None} if s in since.unknown else v for s, v in found.items()}
    notes += [f"{gone} {why}, so it is not in it." for gone, why in missing.items()]
    notes += [ONE_ACCOUNT] if account else []
    notes += [THEN] if on else []
    whole = _book(rows, drafts, found, extra, market)
    wanted = [*limits, *(x for d in drafts for x in d.limits)]
    whole = replace(
        whole, strangers=_strangers(ctx, wanted, found, market), account=account, on=on,
        moved=since.code, unsure_count=since.unsure | since.unknown, unknown_count=since.unknown,
        notes=(*notes, *whole.notes),
    )  # fmt: skip
    if len(rows) == 1:
        return whole
    each = (_book([r], [d], found, (), market) for r, d in zip(rows, drafts, strict=True))
    return replace(whole, limits=(), targets=(), each=tuple(
        replace(one, strangers=whole.strangers, moved=since.code, on=on,
                unsure_count=whole.unsure_count, unknown_count=whole.unknown_count)
        for one in each
    ))  # fmt: skip


def _with_the_rest(
    ctx: Context, since: shares_since.Since, rows: list[dict], drafts: list[Draft],
    found: dict[str, dict], chosen: set, on: date | None,
) -> shares_since.Since:  # fmt: skip
    """A part of a share is cut from the account, and other saved portfolios may hold more of it."""
    market, names = drafts[0].market, [r["name"] for r in rows]
    every = [(r, Draft.model_validate(r["content"])) for r in _saved(ctx, EVERY, on)[0]]
    every = [(r, d) for r, d in every if d.market == market]
    for _, held in every:
        ctx.take_over(held.sources, [])
    new = renamed.names(ctx, set().union(*(renamed.named_in(d) for _, d in every)), market)
    everything = [renamed.today(d, new) for _, d in every]

    def shown(n: int, row: Row) -> bool:
        mine = not chosen or accounts.who(row.account, row.account_id) in chosen
        return mine and every[n][0]["name"] in names

    made = shares_since.correct(
        ctx, everything, [r["counted"] for r, _ in every], found, market, on, shown
    )
    grown = {r["name"]: [new for old, new in zip(before.rows, d.rows, strict=True) if shown(n, old)]
             for n, ((r, _), before, d) in enumerate(zip(every, everything, made.drafts,
                                                         strict=True))}  # fmt: skip
    return replace(made, drafts=[
        d.model_copy(update={"rows": grown[name]}) for name, d in zip(names, drafts, strict=True)
    ])  # fmt: skip


def beside(ctx: Context, book: Book) -> list[Book]:
    """The other portfolios of the same market that you own. Together with this one they are your
    account. One that cannot be read now is there with a hole in it."""
    if any(d.plan for d in book.drafts):
        return []

    def read() -> list[str]:
        with ctx.space() as conn:
            return [
                r["name"]
                for r in store.current(conn)
                if r["name"] not in book.names
                and not r["content"].get("plan")
                and r["content"]["market"] == book.market
            ]

    found = []
    for name in ctx.step("other portfolios", read):
        try:
            found.append(load(ctx, name))
        except (DataGap, CannotDo):
            found.append(Book(book.market, names=(name,), holes="not_read"))
    return found


def _typed(extra: Iterable[str], limits: Iterable[Limit], more: Iterable[str]) -> set[str]:
    """Every symbol that the person typed for this answer."""
    return {*extra, *(s.upper() for s in more),
            *(x.name.upper() for x in limits if x.what == "symbol")}  # fmt: skip


def read(ctx: Context, name: str, version: int | None = None) -> tuple[dict, Draft]:
    """One saved version, with the rights of the files it came from."""
    with ctx.space() as conn:
        row = store.one(conn, name, version) if version else store.newest(conn, name)
    if row is None or row["kind"] == "deleted":
        what = f"version {version} of {name}" if version else f"saved portfolio called {name}"
        raise CannotDo(f"there is no {what}", "no_portfolio")
    held = Draft.model_validate(row["content"])
    ctx.take_over(held.sources, [])
    return row, held


def _spelt(drafts: list[Draft]) -> list[Draft]:
    """Each account written one way in all of them, and two that are shown alike told apart."""
    shown = accounts.spellings((r.account, r.account_id) for d in drafts for r in d.rows)
    return [d.model_copy(update={"rows": [
        r.model_copy(update=dict(zip(("account", "account_id"), shown[r.account, r.account_id],
                                     strict=True))) if r.account else r
        for r in d.rows
    ]}) for d in drafts]  # fmt: skip


def _only(account: str, rows: list[dict], drafts: list[Draft]) -> tuple[str, list[Draft]]:
    """One account as it is saved, and only what is in it. Rows of the file that nobody could use
    may belong to it, so they stay."""
    known = shortened({r.account or NO_ACCOUNT for d in drafts for r in d.rows}, in_own_words)
    wanted = name_key(account)
    # A model has only read the short form, and a person may copy it from an answer.
    if not (said := [k for k, cut in known.items() if wanted in (name_key(k), name_key(cut))]):
        # The name that a person typed, where the file's short form is shown.
        asked = accounts.who(account)
        said = [r.account or NO_ACCOUNT for d in drafts for r in d.rows
                if accounts.who(r.account, r.account_id) == asked]  # fmt: skip
    if not said:
        names = " and ".join(r["name"] for r in rows)
        has = ", ".join(known.values())
        raise CannotDo(f"{names} has no account called {account}. It has: {has}", "no_account")
    return said[0], [d.model_copy(update={
        "rows": [r for r in d.rows if (r.account or NO_ACCOUNT) in said],
        "cash": ZERO, "limits": [], "targets": [],
    }) for d in drafts]  # fmt: skip


def _book(
    rows: list[dict], drafts: list[Draft], found: dict[str, dict], extra: Iterable[str],
    market: str,
) -> Book:  # fmt: skip
    merged = _merge([r for d in drafts for r in d.rows])
    held = {m["symbol"] for m in merged if not m["why"]}
    new = [_wanted(symbol, found) for symbol in dict.fromkeys(extra)]
    merged += [m for m in new if m["symbol"] not in held]
    positions = tuple(_position(m, found.get(m["symbol"], {})) for m in merged)
    seen = {m["symbol"] for m in merged}
    return Book(
        market=market, positions=positions, cash=sum((d.cash for d in drafts), ZERO),
        names=tuple(r["name"] for r in rows), drafts=tuple(drafts),
        versions={r["name"]: r["version"] for r in rows},
        counted={r["name"]: r["counted"] for r in rows}, limits=tuple(drafts[0].limits),
        targets=tuple(drafts[0].targets), unused=tuple(u for d in drafts for u in d.unused),
        doubt=next((d.unsure for d in drafts if d.unsure), ""),
        holes=next((d.holes for d in drafts if d.holes), ""),
        as_of=min((p.price_day for p in positions if p.price_day), default=None),
        notes=tuple(dict.fromkeys(n for s, about in found.items() if s in seen
                                  for n in about.get("notes", []))),
    )  # fmt: skip


def _strangers(
    ctx: Context, limits: Iterable[Limit], found: dict[str, dict], market: str
) -> frozenset[str]:  # fmt: skip
    """A limit on a mistyped symbol would look kept for ever."""
    asked = sorted({x.name.upper() for x in limits if x.what == "symbol"}
                   - {s for s, about in found.items() if about.get("kind")})  # fmt: skip

    def unknown() -> list[str]:
        gone = []
        for symbol in asked:
            try:
                ctx.data.instrument(symbol, market)
            except DataGap:
                gone.append(symbol)
        return gone

    return frozenset(ctx.step("limit symbols", unknown) if asked else ())


def nothing_held(
    ctx: Context, market: str, money: Decimal, symbols: Iterable[str],
    limits: Iterable[Limit] = (), typed: Iterable[str] = (),
) -> Book:  # fmt: skip
    """Only money, and shares that may be bought with it."""
    ctx.own("the money you entered")
    extra = sorted({s.upper() for s in symbols})
    mine = _typed(extra, limits, typed)
    renamed.refuse(mine, renamed.names(ctx, mine, market))
    found = ctx.step("prices", lambda: look(ctx, extra, market))
    positions = tuple(_position(_wanted(s, found), found[s]) for s in extra)
    return Book(market=market, positions=positions, cash=money, names=("New portfolio",),
                as_of=min(p.price_day for p in positions),
                strangers=_strangers(ctx, limits, found, market),
                notes=tuple(n for s in extra for n in found[s].get("notes", [])))  # fmt: skip


def _wanted(symbol: str, found: dict[str, dict]) -> dict:
    """A share that is not held yet. It needs a market price."""
    if found.get(symbol, {}).get("price") is None:
        why = found.get(symbol, {}).get("gap", "it is not in the data")
        raise CannotDo(f"{symbol} cannot be used: {why}", "no_price")
    return {"key": symbol, "symbol": symbol, "why": "", "quantity": ZERO, "rows": []}


KEPT = ("name", "version", "held", "made_from")


def _saved(ctx: Context, name: str, on: date | None) -> tuple[list[dict], dict[str, str]]:
    """The versions to use, and why a portfolio had none on that day. Read once in a run: a
    version saved in the middle of it changes nothing."""
    every = not name or name == EVERY

    def read() -> dict:
        with ctx.space() as conn:
            if on:
                asked = store.names(conn) if every else [name]
                held = {n: store.on_day(conn, n, on) for n in asked}
                found = [r for r in held.values() if r]
                late = {n: GONE if store.deleted_by(conn, n, on) else LATE
                        for n, r in held.items() if not r}  # fmt: skip
            elif every:
                found, late = store.current(conn), {}
            else:
                row = store.newest(conn, name)
                found, late = [row] if row and row["kind"] == "saved" else [], {}
        # A plan is not something you own.
        kept = [r for r in found if not (every and r["content"].get("plan"))]
        # The step keeps what was read as the table has it: sealed.
        return {"late": late, "rows": [
            {"counted": store.counted_on(r), **{k: r[k] for k in KEPT}}
            for r in kept
        ]}  # fmt: skip

    seen = ctx.step("holdings", read)
    if not seen["rows"]:
        raise CannotDo(_none(ctx, name, every, on), "no_portfolio")
    opened = [
        r | {
            "content": store.with_rules(
                store.unseal(ctx.tenant_id, r["name"], r["held"]), r["made_from"]
            ),
            "counted": date.fromisoformat(r["counted"]),
        } for r in seen["rows"]
    ]  # fmt: skip
    return opened, seen["late"]


def _none(ctx: Context, name: str, every: bool, on: date | None) -> str:
    """Why there is nothing to use, and what there is."""
    with ctx.space() as conn:
        held = store.current(conn)
        days = [r["of"] for r in store.history(conn, name) if r["of"]]
        gone = bool(on) and store.deleted_by(conn, name, on)
    if on and gone:
        return f"{name} {GONE}"
    if on and days:
        first = min(days)
        return (
            f"{name} has no holdings for {on:%d %b %Y}: its first version counts from "
            f"{first:%d %b %Y}"
        )
    if every:
        return "there is no saved portfolio yet" + (" for that day" if on else "")
    has = f". You have {', '.join(r['name'] for r in held)}" if held else ""
    return f"there is no saved portfolio called {name}{has}"


def _merge(rows: list[Row]) -> list[dict]:
    """The same share in two accounts is one holding. Lost rows are never put together."""
    found: dict[str, dict] = {}
    for number, row in enumerate(rows, 1):
        key = f"row {number}" if row.why else row.symbol
        one = found.setdefault(key, {"key": key, "symbol": row.symbol, "why": row.why,
                                     "quantity": ZERO, "rows": []})  # fmt: skip
        one["quantity"] += row.quantity
        one["rows"].append(row)
    return list(found.values())


def _position(merged: dict, seen: dict[str, Any]) -> Position:
    rows: list[Row] = merged["rows"]
    costs = [r.quantity * r.average_cost for r in rows if r.average_cost is not None]
    stated = [r for r in rows if r.price is not None]
    price, day, live = seen.get("price"), seen.get("day"), seen.get("price") is not None
    if live:
        price, day = Decimal(price), date.fromisoformat(day)
    elif stated:
        # The newest statement counts for the same share in several accounts.
        last = max(stated, key=lambda r: r.price_day or date.min)
        price, day = last.price, last.price_day
    first = rows[0] if rows else None
    whole = rows and len(costs) == len(rows)
    return Position(
        key=merged["key"], symbol=merged["symbol"],
        name=seen.get("name") or (first and (first.name or first.isin)) or merged["symbol"],
        kind=seen.get("kind") or (first.kind if first else "share"),
        quantity=merged["quantity"], price=price, price_day=day, live=live,
        average_cost=sum(costs, ZERO) / merged["quantity"] if whole else None,
        accounts=tuple(dict.fromkeys(r.account for r in rows if r.account)),
        sector=seen.get("sector", ""), industry=seen.get("industry", ""),
        said=next((r.sector for r in rows if r.sector), ""), proven=bool(seen.get("kind")),
        indexes=tuple(seen.get("indexes", [])), basis=seen.get("basis", ""), why=merged["why"],
    )  # fmt: skip
