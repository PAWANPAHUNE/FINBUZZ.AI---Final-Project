"""How brokers and depositories name the columns of their files.

The headers come from public importers and sample files, named beside each layout, except those of
the contract note, which were written from memory. None has been
tried on a statement of a real person yet. A table that fits no layout is read by the usual words.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Literal

from finbuzz.files import units
from finbuzz.files.units import Unit

What = Literal["holdings", "trades"]
_LONGEST = 200

_COUNT = re.compile(r"\(nos\.?\)", re.I)
# A table with one of these tells what happened, not what is held.
_EVENTS = {
    "action", "corporate action", "ex date", "record date", "side", "trade type", "buy sell",
    "transaction type", "sell value", "sell price", "sell date", "sale value", "sale price",
    "sale date", "realised p&l", "realized p&l", "realised gain", "realized gain", "exit price",
    "realised profit", "realized profit", "trade date", "transaction date",
}  # fmt: skip


def plain(header: str) -> str:
    """`Avg. Price (₹ in lakh)` becomes `avg price`. `Header.units` keeps what is cut here."""
    text = _COUNT.sub(" ", units.without(header[:_LONGEST], header=True))
    words = re.sub(r"[^a-z0-9&%]", " ", text.lower()).split()
    return " ".join(words[:-1] if words[-1:] == ["in"] else words)


def _words(text: str) -> tuple[str, ...]:
    return tuple(w.strip() for w in text.split(","))


# The first name that is found wins, so the surest comes first.
SHARED: dict[str, tuple[str, ...]] = {
    "isin": _words("isin, isin code, isin no, isin number, isin ucc, isin stock symbol,"
                   "scrip isin"),
    "symbol": _words("symbol, trading symbol, tradingsymbol, stock symbol, nse symbol, ticker,"
                     "instrument, scrip contract, scrip"),
    "name": _words("company name, stock name, security name, scheme name, fund name, scrip name,"
                   "isin description, name of security, security contract description, security,"
                   "company, name, description"),
    "account": _words("folio no, folio number, folio, demat account, account, account no"),
    "exchange": _words("exchange, exch"),
    "segment": _words("segment, asset class, asset type, instrument type"),
    "expiry": _words("expiry date, expiry"),
}  # fmt: skip
HOLDINGS: dict[str, tuple[str, ...]] = {
    "quantity": _words("total quantity, quantity, qty, net qty, net quantity, holding qty,"
                       "holding quantity, quantity available, current bal, current balance,"
                       "no of shares, number of shares, no of units, units, closing bal units,"
                       "balance units, unit balance, shares, balance"),
    "t1": _words("t1 quantity, quantity t1, t1 qty, qty t1, t1, t1 holding, t1 holding quantity,"
                 "unsettled quantity, unsettled qty"),
    "pledged": _words("pledged quantity, pledged qty, pledge quantity, pledge qty, pledged units,"
                      "quantity pledged, pledge bal, pledged balance"),
    "margin": _words("quantity pledged margin"),
    "loan": _words("quantity pledged loan"),
    "average_cost": _words("average price, avg price, avg cost, average cost, average buy price,"
                           "average cost price, avg cost price, avg trading price, buy average,"
                           "avg buy price, average cost per units, average cost per unit, avg rate,"
                           "average nav, buy price"),
    "invested": _words("invested value, value at cost, buy value, total cost, invested amount,"
                       "amount invested, cumulative amount invested, cost value, investment value"),
    "price": _words("ltp, closing price, current price, market price, previous closing price, nav,"
                    "current nav per unit, current market price, close price, market rate, rate,"
                    "current nav"),
    "value": _words("current value, cur val, closing value, value at market price, market value,"
                    "valuation, present value, value"),
    "gain": _words("unrealised p&l, unrealized p&l, p&l, unrealized profit loss,"
                   "unrealised profit loss, overall gain loss"),
}  # fmt: skip
TRADES: dict[str, tuple[str, ...]] = {
    "side": _words("trade type, buy sell, buy b sell s, side, transaction type, type, action, b s"),
    "quantity": _words("quantity, qty, trade qty, executed qty, units, net qty"),
    "price": _words("price, trade price, rate, avg traded price, net rate, average price,"
                    "gross rate trade price per unit, trade price per unit"),
    "buy_price": _words("buy price"),
    "sell_price": _words("sell price"),
    "amount": _words("value, amount, trade value, total value"),
    # A bare "Date" beside the day of the transaction is that of its settlement.
    "day": _words("trade date, execution date and time, order execution time, transaction date,"
                  "date, order date"),
    "clock": _words("trade time, order execution time, time"),
    "trade_id": _words("trade id, trade num, trade no, trade number"),
    "order_id": _words("order id, exchange order id, order no, order number"),
    "status": _words("order status, status"),
}  # fmt: skip


@dataclass(frozen=True)
class Layout:
    name: str
    what: What
    has: frozenset[str]
    """All of these headers must be there."""
    source: str
    columns: Mapping[str, str] = field(default_factory=dict)
    """Where this layout uses a usual word in another way. An empty name means: do not use."""
    total_price: bool = False
    """The price column holds the value of the whole trade."""
    day_order_known: bool = True


def _layout(name: str, what: What, headers: str, source: str, **more) -> Layout:
    return Layout(name, what, frozenset(plain(h) for h in headers.split(",")), source, **more)


_TRADEBOOKS = "javatarz/wealth-tracker docs/research/broker-tradebook-formats.md"
_CASPARSER = "codereverser/casparser"
_STOKLORE = "Karthik002002/Stoklore mobile/check.mjs"
LAYOUTS = (
    _layout("Zerodha tradebook", "trades",
            "symbol,isin,trade_date,exchange,segment,trade_type,quantity,price,trade_id,order_id",
            _TRADEBOOKS),
    _layout("Zerodha Console holdings", "holdings",
            "Symbol,ISIN,Quantity Available,Quantity Pledged (Margin),Quantity Pledged (Loan),"
            "Average Price", _TRADEBOOKS),
    _layout("Zerodha Kite holdings", "holdings", "Instrument,Qty.,Avg. cost,LTP,Cur. val,P&L",
            _STOKLORE),
    _layout("Groww order history", "trades",
            "Stock name,Symbol,ISIN,Type,Quantity,Value,Exchange Order Id,Execution date and time,"
            "Order status", _TRADEBOOKS, total_price=True),
    _layout("Groww holdings", "holdings",
            "Stock Name,ISIN,Quantity,Average buy price,Buy value,Closing price,Closing value",
            _STOKLORE),
    _layout("Groww mutual funds", "holdings",
            "Scheme Name,AMC,Folio No.,Units,Invested Value,Current Value", _STOKLORE),
    _layout("Upstox tradebook", "trades",
            "Company,Scrip Code,Segment,Side,Quantity,Price,Trade Num,Trade Time,Date",
            _TRADEBOOKS),
    _layout("Upstox holdings", "holdings", "Instrument,Net Qty,Avg Price,LTP,Current Value,P&L",
            _STOKLORE),
    _layout("Angel One tradebook", "trades",
            "Scrip/Contract,Segment,Buy/Sell,Quantity,Buy Price,Sell Price,Order ID,Date",
            _TRADEBOOKS, day_order_known=False),
    _layout("Angel One holdings", "holdings",
            "Company Name,ISIN,Total Quantity,Avg Trading Price,LTP,Invested Value,Market Value",
            "DhananjaySarathe/stock-tax-pro src/lib/angelOneHoldingsParser.ts"),
    # Its "Stock Symbol" is ICICI's own code (RELIND), not that of the exchange.
    _layout("ICICI Direct holdings", "holdings",
            "Stock Symbol,Company Name,ISIN Code,Qty,Average Cost Price,Value At Cost,"
            "Value At Market Price", "unloan83/Portfolio portfolio.csv", columns={"symbol": ""}),
    _layout("CDSL demat statement", "holdings",
            "ISIN,Security,Current Bal,Free Bal,Market Price,Value", _CASPARSER),
    _layout("CDSL holdings file", "holdings", "ISIN,Security Name,Current Bal,Free Bal,Rate,Value",
            _STOKLORE),
    _layout("CDSL mutual fund units", "holdings", "Scheme Name,ISIN,Folio No.,NAV,Valuation",
            _CASPARSER),
    _layout("NSDL equity shares", "holdings",
            "ISIN / Stock Symbol,Company Name,Face Value,No. of Shares,Market Price,Value",
            _CASPARSER),
    _layout("NSDL mutual fund folios", "holdings",
            "ISIN / UCC,ISIN Description,Folio No.,No. of Units,Total Cost,Current Value",
            _CASPARSER),
    _layout("Contract note", "trades",
            "Order No.,Trade No.,Trade Time,Security / Contract description,Buy(B) / Sell(S),"
            "Quantity", "from memory; no source was looked up"),
)  # fmt: skip
GENERIC = {
    "holdings": Layout("Table of holdings", "holdings", frozenset(), ""),
    "trades": Layout("Table of trades", "trades", frozenset(), ""),
}


@dataclass(frozen=True)
class Header:
    layout: Layout
    columns: dict[str, int]
    units: dict[str, Unit | None]
    """What the header of a column says of its unit. None when it says two things at once."""
    texts: tuple[str, ...]
    twice: tuple[str, ...] = ()
    """Columns that are not used, because another one has the same name."""
    named: tuple[str, ...] = ()
    """The headers as the file has them."""

    def says(self, name: str) -> str:
        return self.texts[self.columns[name]] if name in self.columns else ""

    @property
    def money(self) -> list[int]:
        """Columns that name the money of each row."""
        return [i for i, t in enumerate(self.named) if names_money(t)]

    @property
    def other_counts(self) -> list[int]:
        """Columns that count shares and that no rule here uses."""
        used = set(self.columns.values())
        return [i for i, t in enumerate(self.texts) if i not in used and _COUNTS.search(t)]


_NAMES_MONEY = re.compile(r"currency|(?<![a-z])ccy(?![a-z])|^\W*curr\W*$")


def names_money(header: str) -> bool:
    """A column such as "Currency", "price_currency" or "Ccy.". "Curr. Price" is a current one. A
    currency rate counts too: its cells are numbers, which `units.code` takes for no name. Files
    and pasted text both ask here."""
    return bool(_NAMES_MONEY.search(header[:_LONGEST].lower()))


_OTHER_MONEY = re.compile(
    r"settle|base|account|a/?c(?![a-z])|charge|fee|commission|brokerage|report|home|pay|fund|tax"
)


def names_price_money(header: str) -> bool:
    """A column of the money of the price. The money of the settlement, or of the charges, says
    nothing about it."""
    return names_money(header) and not _OTHER_MONEY.search(header[:_LONGEST].lower())


_COUNTS = re.compile(r"\b(?:qty|quantity|units|bal|balance|shares)\b")


def recognise(row: list[str]) -> Header | None:
    """The layout and the place of each column, or None when the row is no header."""
    headers = [plain(c) for c in row]
    known = set(headers) - {""}
    if len(known) < 2 or any(re.fullmatch(r"[\d ]{1,200}", h) for h in known):
        return None
    fits = [x for x in LAYOUTS if x.has <= known]
    if fits:
        layout = max(fits, key=lambda x: len(x.has))
        return _header(row, headers, layout)
    for layout in (GENERIC["trades"], GENERIC["holdings"]):
        found = _header(row, headers, layout)
        if _enough(layout.what, found.columns) and not (
            layout.what == "holdings" and known & _EVENTS
        ):
            return found
    return None


def _header(row: list[str], headers: list[str], layout: Layout) -> Header:
    columns = _columns(headers, layout)
    twice = tuple(n for n, i in columns.items() if headers.count(headers[i]) > 1)
    columns = {n: i for n, i in columns.items() if n not in twice}
    said = {n: units.agreed(units.declared(row[i][:_LONGEST], header=True))
            for n, i in columns.items()}  # fmt: skip
    return Header(layout, columns, said, tuple(headers), twice, tuple(row))


def _columns(headers: list[str], layout: Layout) -> dict[str, int]:
    words = SHARED | (TRADES if layout.what == "trades" else HOLDINGS)
    found: dict[str, int] = {}
    for name, usual in words.items():
        wanted = (plain(layout.columns[name]),) if name in layout.columns else usual
        for word in wanted:
            if (
                word
                and word in headers
                and (name == "clock" or headers.index(word) not in found.values())
            ):
                found[name] = headers.index(word)
                break
    return found


def _enough(what: What, columns: Mapping[str, int]) -> bool:
    if not columns.keys() & {"isin", "symbol", "name"} or "quantity" not in columns:
        return False
    if what == "holdings":
        return True
    return {"side", "day"} <= columns.keys() and bool(
        columns.keys() & {"price", "buy_price", "amount"}
    )
