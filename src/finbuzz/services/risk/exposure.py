"""What you own, against your own limits, and how long it would take to sell it."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import timedelta
from decimal import Decimal

from pydantic import Field

from finbuzz.finance import risk
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Table, capability
from finbuzz.services.portfolio import limits
from finbuzz.services.priced import corrected_only
from finbuzz.services.risk import own
from finbuzz.services.risk.common import (
    MARKET,
    MONEY,
    SAMPLE,
    SERVICE,
    Holding,
    Market,
    Percent,
    day_of,
    is_old,
)  # fmt: skip
from finbuzz.services.risk.held import NONE, Held, Worth, read
from finbuzz.services.words import many

TOP = 5
USUAL = {"holding": Decimal(20), "sector": Decimal(35)}
"""Common habits, for whoever has set no limit. They are never called the person's own."""
SAVED_AS = {"holding": "one_holding", "sector": "one_sector", "all holdings": "all_holdings"}
YOURS, USUALLY = "yours", "a usual mark, not yours"
VOLUME_DAYS = 20
UNKNOWN = "not known"
FUND = "fund, contents not verified"
EVERYTHING = "everything"


class ExposureInput(Held):
    cash: Decimal | None = Field(
        None, ge=0, description="Money not invested, counted in the total. Left empty, the money "
        "saved with the portfolio",
    )  # fmt: skip
    most_position: Percent | None = Field(
        None, description="Your limit for one holding, in percent of everything. Left empty, the "
        f"one saved with the portfolio, or else the usual mark of {USUAL['holding']}. The one you "
        "saved under Risk limits counts in any case",
    )  # fmt: skip
    most_sector: Percent | None = Field(
        None, description="Your limit for one sector, in percent of everything. Left empty, the "
        f"one saved with the portfolio, or else the usual mark of {USUAL['sector']}",
    )  # fmt: skip
    most_invested: Percent | None = Field(
        None, description="Your limit for all holdings together, in percent of everything. Left "
        "empty, the one saved with the portfolio",
    )  # fmt: skip
    market: Market = MARKET


@capability(
    id="risk.exposure", service=SERVICE, title="Exposure and concentration",
    does="Where most of your money is: the percent of each holding and sector you typed or saved, "
    "and which limit is broken",
    items=("X-AT-055", "X-AT-056"), private=True, example={"holdings": SAMPLE, "cash": 10000},
)  # fmt: skip
def exposure(ctx: Context, given: ExposureInput) -> Answer:
    held = read(ctx, given, given.market)
    worth, sector, funds, unproven = held.value, held.sector, held.funds, held.unproven
    cash = held.cash if given.cash is None else given.cash
    invested = held.total
    total = invested + float(cash)
    part = {s: 100 * v / total for s, v in worth.items()}
    name_of = {s: name or (FUND if s in funds else UNKNOWN) for s, name in sector.items()}
    by_sector: dict[str, float] = {}
    for symbol, percent in part.items():
        by_sector[name_of[symbol]] = by_sector.get(name_of[symbol], 0) + percent
    mine = own.saved(ctx, held.market)
    account = None if given.on else mine
    marks, other = _marks(given, held, account), _saved_limits(held, cash)
    passed = _passed(marks, worth, by_sector, total)
    # What is a mark already is not told twice.
    extra = [c for c in other if not _is_mark(c, marks)]
    passed += [_as_passed(c) for c in extra if c.status == "broken"]
    hhi = risk.concentration(list(worth.values()))
    unknown = sorted(s for s, name in sector.items() if not name and s not in funds)
    notes = [*(account.notes if account else [own.EARLIER] if mine else [])]
    if any(m.whose == USUALLY for m in marks):
        notes.append("A usual mark is only a common habit. It was not made for you: enter or save "
                     "your own limit.")  # fmt: skip
    if unknown:
        notes.append(f"Sector not known, so not checked: {', '.join(unknown)}.")
    if funds:
        notes.append(
            f"Contents not verified: {', '.join(funds)}. The shares inside a fund are not known "
            "here, so they are in no sector and may break a limit."
        )
    if unproven:
        notes.append(
            f"Contents not verified: {', '.join(unproven)}. The sector is the one you typed, and "
            "it is not known here whether this is a single share or a fund."
        )
    if held.book and given.cash is not None and given.cash != held.cash:
        notes.append("The money you typed counts, and not the money saved with the portfolio.")
        if held.book.each and other:
            notes.append(
                "For the limits, each portfolio is tested with the money saved with it, because "
                "nobody can say to which of them the typed money belongs."
            )
    open_ = [c for c in other if c.status == "not verified"]
    unchecked = bool(unknown or funds or unproven or open_)
    unsure = held.unsure or ("contents_unknown" if unchecked else "")
    ranked = sorted(part, key=part.get, reverse=True)
    money = MONEY[held.market]
    return Answer(
        headline=_headline(passed, unsure, marks, mine, len(extra)),
        facts=[
            Fact(label="Value of all holdings", value=round(invested, 2), unit=money),
            Fact(label="Money not invested", value=round(cash, 2), unit=money),
            Fact(label="Invested", value=round(100 * invested / total, 2), unit="%"),
            Fact(label="Largest holding", value=round(part[ranked[0]], 2), unit="%"),
            Fact(label="Largest holdings together", unit="%", how="the five largest",
                 value=round(sum(part[s] for s in ranked[:TOP]), 2)),
            Fact(label="Concentration (HHI)", value=round(hhi, 4),
                 how="sum of squared shares of the invested money; 1 is a single holding"),
            Fact(label="Counts like this many equal holdings", value=round(1 / hhi, 1),
                 how="1 / HHI"),
            *held.facts,
        ],
        tables=[
            *passed_tables(passed),
            *limits.tables(other, "Limits saved with the portfolio"),
            Table(title="Holdings", columns=["Symbol", "Sector", "Value", "Share"],
                  units=["", "", money, "%"],
                  rows=[[s, name_of[s], round(worth[s], 2), round(part[s], 2)] for s in ranked]),
            Table(title="Sectors", columns=["Sector", "Share"], units=["", "%"],
                  rows=[[n, round(p, 2)] for n, p in
                        sorted(by_sector.items(), key=lambda x: -x[1])]),
        ],
        notes=[*notes, *held.notes], as_of=held.day, market=held.market,
        status="partial" if unsure else "ok", reason_code=unsure,
        data={"values": worth, "parts": part, "sectors": by_sector, "passed": passed, "hhi": hhi,
              "total": total, "cash": cash, "symbols": held.symbols, "market": held.market,
              "not_verified": [*funds, *unproven, *unknown, *(c.label for c in open_)]},
    )  # fmt: skip


@dataclass(frozen=True)
class Mark:
    """The most that one thing may be, and who says so."""

    what: str
    most: Decimal | None
    whose: str
    account: Decimal | None = None
    """The money that it is a percent of. None: everything that is held, with the cash."""

    @property
    def of(self) -> str:
        return EVERYTHING if self.account is None else own.ACCOUNT


def _marks(given: ExposureInput, held: Worth, account: own.Saved | None) -> list[Mark]:
    """What was typed comes first, then what is saved with this one portfolio, then the habit. The
    limit of the account counts besides them, and with it nobody needs the habit."""
    alone = held.book and not held.book.each
    mine = {x.what: x.most for x in held.book.limits} if alone else {}
    typed = {"holding": given.most_position, "sector": given.most_sector,
             "all holdings": given.most_invested}  # fmt: skip
    made = [Mark("holding", account.percent, YOURS, account.account)] if account else []
    for what, most in typed.items():
        if most is None:
            most = mine.get(SAVED_AS[what])
        if most is None and what == "holding" and account:
            continue
        whose = YOURS if most is not None or what not in USUAL else USUALLY
        made.append(Mark(what, most if most is not None else USUAL.get(what), whose))
    return made


def _saved_limits(held: Worth, cash: Decimal) -> list[limits.Checked]:
    """Every limit that is saved with it, tested as in the health of the portfolio, with the same
    money as the figures here. Of several portfolios each has its own money."""
    if held.book is None:
        return []
    return limits.own(held.book if held.book.each else replace(held.book, cash=cash))


def _as_passed(found: limits.Checked) -> dict:
    above = found.limit.most is not None and found.known > found.limit.most
    count = limits.counts_holdings(found.limit)
    return {
        "what": "saved limit", "name": found.label, "unit": "holdings" if count else "%",
        "now": int(found.known) if count else limits.two(found.known),
        "limit": found.limit.most if above else found.limit.least, "whose": YOURS,
        "of": "" if count else EVERYTHING,
    }  # fmt: skip


def _is_mark(found: limits.Checked, marks: list[Mark]) -> bool:
    """It counts already, as the limit for one holding, one sector or everything."""
    said = {(SAVED_AS[m.what], m.most) for m in marks if m.whose == YOURS and m.of == EVERYTHING}
    most = found.limit.most
    return not found.of and most is not None and (found.limit.what, most) in said


def _passed(marks: list[Mark], worth: dict, by_sector: dict, total: float) -> list[dict]:
    now = {
        "holding": worth, "all holdings": {"": sum(worth.values())},
        "sector": {n: p * total / 100 for n, p in by_sector.items()
                   if n not in (UNKNOWN, FUND, NONE)},
    }  # fmt: skip
    return [
        {"what": m.what, "name": name, "now": round(share, 2), "limit": float(m.most),
         "whose": m.whose, "unit": "%", "of": m.of}
        for m in marks if m.most is not None for name, value in now[m.what].items()
        if own.above(share := 100 * value / float(m.account or total), m.most)
    ]  # fmt: skip


def passed_tables(passed: list[dict]) -> list[Table]:
    """Percent and a number of holdings are never in one column: 3 holdings are not 3%."""
    made = []
    for title, unit in (("Limits broken and marks exceeded", "%"),
                        ("Numbers of holdings outside your limits", "holdings")):  # fmt: skip
        rows = [[p["what"], p["name"], p["now"], p["limit"], p["whose"], p["of"]]
                for p in passed if p["unit"] == unit]  # fmt: skip
        if rows or unit == "%":
            made.append(Table(title=title, units=["", "", unit, unit, "", ""], rows=rows,
                              columns=["What", "Name", "Now", "Limit", "Whose limit",
                                       "In percent of"]))  # fmt: skip
    return made


def count_passed(passed: list[dict]) -> tuple[int, int]:
    """Your limits, and usual marks. One limit that three holdings are above is one limit."""
    limits_ = {(p["whose"], p["what"], p["limit"], p["of"],
                p["name"] if p["what"] == "saved limit" else "") for p in passed}  # fmt: skip
    mine = sum(whose == YOURS for whose, *_ in limits_)
    return mine, len(limits_) - mine


def _headline(
    passed: list[dict], unsure: str, marks: list[Mark], saved: own.Saved | None, more: int
) -> str:  # fmt: skip
    """`saved`: the limits under Risk limits. `more`: limits of the portfolio that are no mark."""
    mine, other = count_passed(passed)
    said = []
    if mine:
        said.append("1 of your limits is broken" if mine == 1 else
                    f"{mine} of your limits are broken")  # fmt: skip
    if other:
        said.append(f"{other} usual mark{' is' if other == 1 else 's are'} exceeded; you have set "
                    "no limit of your own there")  # fmt: skip
    if said:
        return f"{'. '.join(said)}."
    if unsure in ("contents_unknown", "not_matched", "no_price"):
        return "No limit is broken so far, but not every holding could be checked."
    if unsure:
        return "No limit is broken by the saved holdings. Whether they are of today is not certain."
    asked = [f"{m.what} {m.most:g}% of {m.of}" for m in marks
             if m.whose == YOURS and m.most is not None]  # fmt: skip
    asked += [f"{many(more, 'limit')} saved with the portfolio"] if more else []
    if not saved:
        return "You are inside all your limits." if asked else \
            "You are inside the usual marks. You have set no limits of your own."  # fmt: skip
    # Some of them say nothing about holdings, so nobody can say "all".
    inside = f"the limits that were checked: {', '.join(asked)}" if asked else "the usual marks"
    left = len(own.names()) + (not any(m.of == own.ACCOUNT for m in marks))
    return f"You are inside {inside}. {left} of your saved limits are not checked here."


class TradedHolding(Holding):
    usual_volume: Decimal | None = Field(
        None, gt=0, description="Shares traded on a usual day; left out, it comes from the data"
    )


class LiquidityInput(Held):
    holdings: list[TradedHolding] = Field(
        [], max_length=300, description="What you hold, one share on each line. Or choose a saved "
        "portfolio below",
    )  # fmt: skip
    part: Decimal = Field(
        Decimal(10), gt=0, le=100,
        description="Part of a day's trading you want to be at most, in percent",
    )  # fmt: skip
    most_days: int = Field(5, ge=1, le=250, description="Mark a holding that needs more days")
    market: Market = MARKET


@capability(
    id="risk.days_to_exit", service=SERVICE, title="Days to sell everything",
    does="How many trading days each holding needs to be sold without moving its price much",
    items=("N-44", "X-AT-059"), private=True,
    example={"holdings": [{"symbol": "SMALLCO", "quantity": 50000, "price": 80,
                           "usual_volume": 40000}]},
)  # fmt: skip
def days_to_exit(ctx: Context, given: LiquidityInput) -> Answer:
    own = _to_sell(ctx, given)
    asked, today = [s for s in own.quantity if s not in own.volume], day_of(given.on, own.market)
    found, gaps = (
        ctx.data.many_bars(asked, today - timedelta(VOLUME_DAYS * 3), given.on, market=own.market,
                           known_on=given.on)
        if asked else ({}, {})
    )  # fmt: skip
    # A split changes the number of shares traded in a day as well.
    found, gaps = corrected_only(found, gaps)
    rows, slow = [], []
    missing = own.missing | {s: g.reason for s, g in gaps.items()}
    for symbol, quantity in own.quantity.items():
        usual = own.volume.get(symbol)
        if symbol in found and is_old(found[symbol], today):
            missing[symbol] = "it was not traded in the last two weeks"
            continue
        if symbol in found:
            last = found[symbol].frame()["volume"].tail(VOLUME_DAYS)
            usual = float(last.median()) if len(last) == VOLUME_DAYS else None
        if not usual:
            missing.setdefault(symbol, "it was hardly traded, or there are too few days")
            continue
        days = risk.days_to_exit(quantity, usual, float(given.part) / 100)
        rows.append([symbol, quantity, usual, days])
        if days > given.most_days:
            slow.append(symbol)
    if not rows:
        raise CannotDo("the usual volume of these shares is not known", "no_volume")
    rows.sort(key=lambda r: -r[3])
    without = [*(["the holdings whose volume is not known"] if missing else []),
               *(["the funds"] if own.funds else [])]  # fmt: skip
    unsure = "no_volume" if missing else own.unsure
    return Answer(
        headline=f"Selling everything takes about {many(rows[0][3], 'trading day')}"
        + (f", without {' and '.join(without)}." if without else "."),
        facts=[
            Fact(label="Slowest holding", value=rows[0][3], unit="days"),
            Fact(label="Holdings above your limit of days", value=len(slow)),
            Fact(label="Volume not known", value=len(missing)), *own.facts,
        ],
        tables=[
            Table(title="Days to sell", columns=["Symbol", "Held", "Usual volume", "Days"],
                  units=["", "shares", "shares", "days"], rows=rows),
            *([Table(title="Not known", columns=["Symbol", "Why"],
                     rows=[[s, w] for s, w in sorted(missing.items())])] if missing else []),
        ],
        notes=[
            f"Usual volume is the middle value of the last {VOLUME_DAYS} trading days.",
            "In a crash, or in a lower circuit, there may be no buyer at all.",
            *([f"Not sold on an exchange, so not counted: {', '.join(own.funds)}. The fund house "
               "pays such units out itself, at the value of the day."] if own.funds else []),
            *own.notes,
        ],
        status="partial" if unsure else "ok", reason_code=unsure,
        as_of=min((b.last.day for b in found.values()), default=today), market=own.market,
        data={"days": {r[0]: r[3] for r in rows}, "slow": slow, "missing": missing},
    )  # fmt: skip


@dataclass(frozen=True)
class ToSell:
    market: str
    quantity: dict[str, float]
    volume: dict[str, float]
    """Only what the person typed."""
    missing: dict[str, str] = field(default_factory=dict)
    funds: list[str] = field(default_factory=list)
    facts: list[Fact] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    unsure: str = ""


def _to_sell(ctx: Context, given: LiquidityInput) -> ToSell:
    """Only numbers of shares are needed here, so no price has to be known."""
    if not given.portfolio:
        if len({h.symbol for h in given.holdings}) != len(given.holdings):
            raise CannotDo("put each share in one row only", "twice")
        ctx.own("the holdings you entered")
        typed = {h.symbol: float(h.usual_volume) for h in given.holdings if h.usual_volume}
        return ToSell(given.market, {h.symbol: float(h.quantity) for h in given.holdings}, typed)
    held = read(ctx, given, given.market)
    missing = dict.fromkeys(held.lost, "it was not matched to a security")
    count = {s: n for s, n in held.quantity.items() if s not in held.lost | held.navs}
    return ToSell(held.market, count, {}, missing, sorted(held.navs), held.facts, held.notes,
                  held.unsure)  # fmt: skip
