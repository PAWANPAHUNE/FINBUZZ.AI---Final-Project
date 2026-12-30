"""From a file or typed rows to a draft. Nothing is saved here."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from decimal import Decimal
from uuid import UUID

from pydantic import Field

from finbuzz.data.contracts import DataGap, Instrument
from finbuzz.files import accounts, match
from finbuzz.files.holdings import abroad
from finbuzz.services import files
from finbuzz.services.kit import Answer, CannotDo, Context, Given, plain
from finbuzz.services.portfolio import doubts, store
from finbuzz.services.portfolio.content import (
    MOST_ROWS,
    MOST_TRADES,
    Amount,
    Draft,
    Incomes,
    Limits,
    Name,
    Row,
    Targets,
    Trade,
    Trades,
    Typed,
)
from finbuzz.services.risk.common import MARKET, Market, right_money
from finbuzz.services.risk.totals import CONTRACT, contract
from finbuzz.services.risk.tradebook import FOREIGN
from finbuzz.services.saving import local_day

_FILE = {"widget": "file"}
_KINDS = {"equity": "share", "etf": "etf", "mutual_fund": "fund", "derivative": "other"}
NOT_LISTED = "it is not in the list of securities"
NO_LIST = "there is no list of securities to look it up in"


class DraftInput(Given):
    name: Name = Field("Main", description="Name of the portfolio, such as Main or Mother")
    file: UUID | None = Field(
        None, description="A statement with your holdings", json_schema_extra=_FILE
    )
    holdings: list[Typed] = Field(
        [], max_length=MOST_ROWS,
        description="Or type them. A name or an ISIN will do where you do not know the symbol",
    )  # fmt: skip
    names_outside: bool = files.NAMES_OUTSIDE
    trades_file: UUID | None = Field(
        None, description="A statement with your trades, for your returns", json_schema_extra=_FILE
    )
    trades: Trades = Field(
        [], description="Or type them, with the day as 2026-01-05"
    )  # fmt: skip
    income: Incomes = Field(
        [], description="Dividends and interest you received, with the day as 2026-06-10. For a "
        "charge, such as a yearly account fee, the amount is below zero"
    )  # fmt: skip
    counted_on: date | None = Field(
        None, description="Day on which you held exactly this. Left empty, the day that the "
        "statement says, or today for what you type",
    )  # fmt: skip
    cash: Amount = Field(Decimal(0), description="Money in it that is not invested")
    targets: Targets = Field(
        [], description="How your money should be spread, in percent of everything"
    )
    limits: Limits = Field(
        [],
        description="Your limits, in percent of everything. One holding and one sector are for "
        "every single one of them. A group or a symbol needs its name",
    )
    bring_back: int | None = Field(None, ge=1, description="Or the number of an older version")
    market: Market = MARKET


def make(ctx: Context, given: DraftInput) -> Draft:
    """Read once. A run that goes on works with the same rows, also when the file is gone."""
    ways = sum([given.file is not None, bool(given.holdings), given.bring_back is not None])
    if ways == 0:
        raise CannotDo("enter holdings or choose a file")
    if ways > 1:
        raise CannotDo("typed holdings, a file or an older version: only one of them")
    today = local_day(given.market)
    if any(t.day > today for t in given.trades) or any(i.day > today for i in given.income):
        raise CannotDo("a trade or a payment is in the future")
    if given.counted_on and given.counted_on > today:
        raise CannotDo("the day on which you held this is in the future", "bad_day")
    return Draft.model_validate(ctx.step("draft", lambda: _doubted(ctx, given, today)))


def _doubted(ctx: Context, given: DraftInput, today: date) -> dict:
    made = _made(ctx, given, today)
    with ctx.space() as conn:
        now = store.newest(conn, given.name)
    before = now if now and now["kind"] == "saved" else None
    return made | {"look_again": doubts.find(ctx, Draft.model_validate(made), before, today)}


def _made(ctx: Context, given: DraftInput, today: date) -> dict:
    if given.bring_back is not None:
        with ctx.space() as conn:
            old = store.one(conn, given.name, given.bring_back)
        if old is None:
            raise CannotDo(f"there is no version {given.bring_back} of {given.name}", "no_version")
        # A version without a day counts from its saving. Saved again it must not become younger.
        day = given.counted_on or store.counted_on(old)
        return old["content"] | {"as_of": day.isoformat()}
    look = _Look(ctx, given.market, given.names_outside)
    first = len(ctx.sources)
    read = _from_file(ctx, given.file, look, given.counted_on) if given.file \
        else _typed(look, given, given.counted_on or today)  # fmt: skip
    traded = _trades_of(ctx, given.trades_file, look) if given.trades_file else {}
    typed = [_known_trade(look, t) for t in given.trades]
    unused = [*read.pop("unused", []), *traded.pop("unused", [])]
    doubt = read.pop("doubt", "") or traded.pop("doubt", "")
    trades = [*read.pop("trades", []), *traded.pop("trades", []), *typed]
    if len(trades) > MOST_TRADES or len(read["rows"]) > MOST_ROWS:
        raise CannotDo(f"more than {MOST_ROWS} holdings or {MOST_TRADES} trades", "too_long")
    if given.holdings or given.trades or given.income:
        ctx.own("the holdings you entered")
    mine = [s for s in list(ctx.sources.values())[first:] if s.provider == "you"]
    made = Draft(
        market=given.market, cash=given.cash, income=given.income, targets=given.targets,
        limits=given.limits, trades=sorted(trades, key=lambda t: t.day),
        unused=unused, doubt=doubt, **read, sources=[s.model_dump(mode="json") for s in mine],
    )  # fmt: skip
    return plain(made.model_dump(mode="json"))


class _Look:
    """Finds each security once."""

    def __init__(self, ctx: Context, market: str, outside: bool = False) -> None:
        """`outside`: the person lets names of a file go to a search."""
        self.ctx, self.market, self.outside = ctx, market, outside
        self.known: dict[str, Instrument | str] = {}

    def symbol(self, symbol: str) -> Instrument | str:
        """The security, or why there is none."""
        if symbol not in self.known:
            try:
                self.known[symbol] = self.ctx.data.instrument(symbol, self.market)
            except DataGap as gap:
                self.known[symbol] = NOT_LISTED if gap.reason_code == "not_found" else NO_LIST
        return self.known[symbol]

    def named(self, isin: str, symbol: str, name: str) -> tuple[str, str]:
        """Its symbol, or nothing and why."""
        if self.outside:
            isin, symbol, name = files.let_out(self.ctx, (isin, symbol, name))
        find: Callable = lambda text: self.ctx.data.find(text, self.market)  # noqa: E731
        found = match.match(find, isin, symbol, name)
        return found.symbol, "" if found.by != "none" else found.why


def _typed(look: _Look, given: DraftInput, day: date) -> dict:
    rows = []
    for held in given.holdings:
        symbol, why = held.symbol or "", ""
        if not symbol:
            symbol, why = look.named(held.isin, "", held.name)
        found = look.symbol(symbol) if symbol else ""
        known = isinstance(found, Instrument)
        rows.append(Row(
            symbol=symbol, name=(found.name if known else "") or held.name,
            isin=held.isin or (found.isin if known else ""), quantity=held.quantity,
            average_cost=held.average_cost, kind=found.kind if known else held.kind,
            sector=held.sector, account=held.account, price=held.price,
            price_day=day if held.price is not None else None,
            why=why or ("" if known else str(found)),
        ))  # fmt: skip
    return {"rows": rows, "as_of": day}


def _from_file(ctx: Context, file: UUID, look: _Look, day: date | None) -> dict:
    found = ctx.call("files.holdings", file=file, names_outside=look.outside)
    if not found.data["holdings"]:
        raise CannotDo("this file has trades but no holdings. Add it as the file with your trades, "
                       "and type or add the holdings", "no_holdings")  # fmt: skip
    if day and found.as_of and day != found.as_of:
        raise CannotDo(f"the statement is of {found.as_of:%d %b %Y}, and you entered another day. "
                       "Leave the day empty to use that of the statement", "bad_day")  # fmt: skip
    home = look.market == "IN"
    right_money(
        (r["currency"] or (FOREIGN if home and abroad(r["exchange"], r["isin"]) else "")
         for r in found.data["holdings"]), look.market,
    )  # fmt: skip
    rows, matches = [], _matches(found.data, look)
    # The result has the numbers of accounts cut short, so their marks are made of the file.
    read = files.holdings_in(ctx, files.FileInput(file=file)).holdings
    for held, whole in zip(found.data["holdings"], read, strict=True):
        symbol, why = matches[held["isin"], held["symbol"], held["name"]]
        if held["asset_class"] == "derivative":
            symbol, why = "", CONTRACT
        known = look.symbol(symbol) if symbol else ""
        quantity, value = Row.model_validate({"quantity": held["quantity"]}).quantity, held["value"]
        rows.append(Row(
            symbol=symbol, name=held["name"] or held["symbol"], isin=held["isin"],
            quantity=held["quantity"], average_cost=held["average_cost"],
            kind=known.kind if isinstance(known, Instrument)
            else _KINDS.get(held["asset_class"], held["asset_class"]),
            # A name without a number is not cut.
            account=held["account"] if (mark := accounts.who(whole.account).number)
            else whole.account, account_id=mark, why=why,
            price_day=held["as_of"] if value else None,
            price=Row(quantity=value).quantity / quantity if value and quantity else None,
        ))  # fmt: skip
    return {
        "rows": rows, "trades": _trades(found.data, matches), "notes": found.notes,
        "unused": [*found.data["left_out"], *found.data["unread"]],
        "doubt": "" if found.status == "ok" else found.reason_code,
        "holes": _holes(found), "as_of": found.as_of or day,
    }  # fmt: skip


def _holes(found: Answer) -> str:
    """Rows that nobody could use may be holdings. An unread price of a row is no hole."""
    if found.reason_code in ("total_differs", "rows_not_used"):
        return found.reason_code
    return "hidden_cells" if "hidden_cells" in found.data["doubts"] else ""


def _trades_of(ctx: Context, file: UUID, look: _Look) -> dict:
    found = ctx.call("files.holdings", file=file, names_outside=look.outside)
    if not found.data["trades"]:
        raise CannotDo("the file with your trades has no trades", "no_trades")
    home = look.market == "IN"
    right_money(
        (r["currency"] or (FOREIGN if home and abroad(r["exchange"], r["isin"]) else "")
         for r in found.data["trades"]), look.market,
    )  # fmt: skip
    return {
        "trades": _trades(found.data, _matches(found.data, look)),
        "unused": [*found.data["left_out"], *found.data["unread"]],
        "doubt": "" if found.status == "ok" else found.reason_code,
    }


def _matches(data: dict, look: _Look) -> dict[tuple, tuple[str, str]]:
    """What the file service matched for India. For another market it is looked up there."""
    made = {}
    for row in data["matches"]:
        who = row["isin"], row["symbol"], row["name"]
        made[who] = (row["match"]["symbol"], row["match"]["why"]) if look.market == "IN" \
            else look.named(*who)  # fmt: skip
    return made


def _trades(data: dict, matches: dict[tuple, tuple[str, str]]) -> list[Trade]:
    made = []
    for row in files.as_they_happened(data["trades"]):
        symbol, why = matches[row["isin"], row["symbol"], row["name"]]
        if files.is_contract(row["isin"], row["name"] or row["symbol"], row["segment"],
                             row["expiry"]):  # fmt: skip
            symbol, why = "", CONTRACT
        elif row["price"] is None:
            why = "its price could not be read"
        made.append(Trade(
            day=row["at"][:10], side=row["side"], symbol=symbol, quantity=row["quantity"],
            price=row["price"] or 0, name=row["name"] or row["symbol"], why=why,
        ))  # fmt: skip
    return made


def _known_trade(look: _Look, trade: Trade) -> Trade:
    if contract(trade.symbol.upper()):
        return trade.model_copy(update={"symbol": "", "name": trade.symbol.upper(),
                                        "why": CONTRACT})  # fmt: skip
    symbol, why = (trade.symbol.upper(), "") if trade.symbol else look.named("", "", trade.name)
    if symbol and isinstance(found := look.symbol(symbol), str):
        why = found
    return trade.model_copy(update={"symbol": symbol, "why": why})
