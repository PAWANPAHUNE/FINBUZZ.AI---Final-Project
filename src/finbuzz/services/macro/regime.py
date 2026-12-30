"""Which kind of market the ratios between large groups describe, for shares and for crypto."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, date, datetime
from typing import NamedTuple

import pandas as pd
from pydantic import Field

from finbuzz.data.contracts import DataGap
from finbuzz.data.order import over
from finbuzz.finance import regimes
from finbuzz.finance.breadth import Part
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Given, Table, capability
from finbuzz.services.kit import Chart as Picture
from finbuzz.services.macro.common import SERVICE, as_series, points
from finbuzz.services.market.breadth import from_parts
from finbuzz.services.market.common import (
    ON,
    US_LIMITS,
    Market,
    index_rows,
    next_step,
    reading_day,
    say_day,
)

DAYS = 900
OLDEST = 10
"""A monthly ratio may end this many days before the reading."""
FEWEST = 0.5


class Pair(NamedTuple):
    over: str
    under: str
    says: str
    instead: str = ""
    """An index of nearly the same shares, where no free source has a year of the first."""


PAIRS: dict[str, dict[str, Pair]] = {
    "IN": {
        "concentration": Pair("NIFTYNEXT50", "NIFTY50", "The next 50 companies against the 50 "
                                                        "largest"),
        "size": Pair("NIFTYMIDCAP100", "NIFTY50", "Middle-sized companies against the largest",
                     "NIFTYMIDCAP150"),
        "equity_bond": Pair("NIFTY50", "LTGILTBEES", "Shares against a fund of long government "
                                                     "bonds"),
        "sectors": Pair("NIFTYAUTO", "NIFTYFMCG", "Cars against daily goods"),
    },
    "US": {
        "concentration": Pair("RSP", "SPY", "All companies alike against the largest"),
        "credit": Pair("HYG", "LQD", "Risky company bonds against safe ones"),
        "size": Pair("IWM", "SPY", "Small companies against the largest"),
        "equity_bond": Pair("SPY", "TLT", "Shares against long government bonds"),
        "sectors": Pair("XLY", "XLP", "Wishes against daily goods"),
    },
}  # fmt: skip
CURVE = {"IN": ("in.10y", "in.2y"), "US": ("us.10y", "us.2y")}
NAMES = {"concentration": "Width of the rise", "curve": "Long against short interest rates",
         "credit": "Company bonds", "size": "Size of companies", "equity_bond": "Shares and bonds",
         "sectors": "Bold and safe sectors"}  # fmt: skip
MEANS = {
    "broadening": "More and more companies take part.",
    "concentration": "Few large companies carry the market.",
    "contraction": "Money moves to safety.",
    "inflation": "Shares and bonds move together, as when prices rise fast.",
    "in between": "The signs do not agree. The market may be changing.",
}
SCORES = {"broadening": 80, "concentration": 60, "in between": 50, "inflation": 40,
          "contraction": 20}  # fmt: skip
"""What the original exposure-coach makes of each regime, 0 bad to 100 good."""


NO_CURVE = (
    "India has no free source of its two-year bond yield or of company bond prices. So the "
    "interest rate part and the company bond part are left out."
)


class RegimeInput(Given):
    market: Market = Field("IN", description="IN for India, US for the United States")
    on: date | None = ON


def _closes(ctx: Context, name: str, day: date, market: str) -> pd.Series | None:
    try:
        rows = index_rows(ctx, name, day, DAYS, market)["close"]
    except DataGap:
        return None
    return rows if len(rows) and (day - rows.index[-1].date()).days <= OLDEST else None


def _enough(rows: pd.Series | None) -> bool:
    return rows is not None and len(regimes.monthly(rows)) >= regimes.FEWEST_MONTHS


def _curve(ctx: Context, day: date, market: str) -> regimes.Turn | None:
    ten, two = (as_series(points(ctx, n, day)) for n in CURVE[market])
    if ten.empty or two.empty or (day - min(ten.index[-1], two.index[-1]).date()).days > OLDEST:
        return None
    return regimes.curve(ten, two)


@capability(
    id="macro.regime", service=SERVICE, title="Macro regime",
    does="Which phase the economy and the market are in, and whether it changes: compares groups "
         "of shares and bonds over months",
    items=("skill:macro-regime-detector", "X-DIV-02", "X-AT-030"), example={"market": "IN"},
)  # fmt: skip
def regime(ctx: Context, given: RegimeInput) -> Answer:
    day = reading_day(ctx, given.on, given.market)
    pairs = PAIRS[given.market]
    needed = dict.fromkeys(s for p in pairs.values() for s in (p.over, p.under))
    held = {n: _closes(ctx, n, day, given.market) for n in needed}
    swapped = []
    for pair in pairs.values():
        if pair.instead and not _enough(held[pair.over]):
            other = _closes(ctx, pair.instead, day, given.market)
            if _enough(other):
                held[pair.over] = other
                swapped.append(f"No free source has a year of {pair.over}, so {pair.instead} "
                               "stands for it. Its companies are nearly the same.")  # fmt: skip
    turns: dict[str, regimes.Turn | None] = dict.fromkeys(regimes.MACRO_WEIGHTS)
    for name, pair in pairs.items():
        one, other = held[pair.over], held[pair.under]
        if one is not None and other is not None:
            turns[name] = regimes.ratio(name, one, other)
    turns["curve"] = _curve(ctx, day, given.market)
    known = sum(regimes.MACRO_WEIGHTS[n] for n, t in turns.items() if t is not None)
    found = regimes.macro(turns)
    if found is None or known < FEWEST:
        lost = ", ".join(NAMES[n].lower() for n, t in turns.items() if t is None)
        curve = f". {NO_CURVE}" if given.market == "IN" and turns["curve"] is None else ""
        raise CannotDo(f"only {known:.0%} of the method can be read for {say_day(day)}, with no "
                       f"reading for {lost}: see on the page Sources which source gives such "
                       f"prices, or choose an earlier day{curve}", "too_few_parts",
                       "missing")  # fmt: skip
    read = len(regimes.MACRO_WEIGHTS) - len(found.missing)
    from_part = f", from {read} of {len(regimes.MACRO_WEIGHTS)} parts" if found.missing else ""
    return Answer(
        headline=f"{found.regime.capitalize()} on {say_day(day)}{from_part}, {found.sureness} "
                 f"certainty. {MEANS[found.regime]}",
        facts=[
            Fact(label="Kind of market", value=found.regime),
            Fact(label="Certainty", value=found.sureness),
            Fact(label="Strength of the change", value=found.score,
                 how=f"0 stable to 100, weighted average of the {read} parts that could be read"),
            Fact(label="State of the change", value=found.zone),
        ],
        tables=[_parts(pairs, turns), Table(
            title="Points for each kind of market", columns=["Kind", "Points"],
            rows=[[n, p] for n, p in sorted(found.points.items(), key=lambda x: -x[1])])],
        charts=[_ratio_chart(pairs[n], held) for n in ("concentration", "size")
                if turns[n] is not None],
        notes=[US_LIMITS, *_unknown(found.missing), *swapped,
               *([NO_CURVE] if given.market == "IN" and turns["curve"] is None else [])],
        as_of=day, market=given.market, status="partial" if found.missing else "ok",
        reason_code="part_missing" if found.missing else "",
        data={"day": day, "regime": found.regime, "score": SCORES[found.regime],
              "sureness": found.sureness, "change": found.score, "missing": found.missing,
              **({"without": _not_counted(read, given.market, found.missing)}
                 if found.sureness == regimes.UNSURE else {})},
    )  # fmt: skip


def _not_counted(read: int, market: str, missing: tuple[str, ...]) -> str:
    """Why the daily limit on shares leaves this reading out, and what would let it in."""
    said = (
        f"its certainty is very low ({read} of {len(regimes.MACRO_WEIGHTS)} parts could be "
        "read), and the method's author does not count such a reading"
    )
    return f"{said}. {NO_CURVE}" if market == "IN" and "curve" in missing else said


def _unknown(missing: tuple[str, ...]) -> list[str]:
    lost = ", ".join(NAMES[n].lower() for n in missing)
    return [f"Not known: {lost}. The others count for more."] if missing else []


def _parts(pairs: Mapping[str, Pair], turns: Mapping[str, regimes.Turn | None]) -> Table:
    what = {"curve": "Ten-year yield less two-year yield",
            "credit": "Risky company bonds against safe ones"}  # fmt: skip
    return Table(
        title="Parts", columns=["Part", "Compares", "Direction", "Strength", "Months since turn"],
        rows=[[NAMES[n], pairs[n].says if n in pairs else what[n],
               t.direction if t else "not known", t.score if t else None,
               t.crossed if t else None] for n, t in turns.items()],
    )  # fmt: skip


def _ratio_chart(pair: Pair, held: Mapping[str, pd.Series | None]) -> Picture:
    both = pd.concat([regimes.monthly(held[pair.over]), regimes.monthly(held[pair.under])],
                     axis=1, join="inner")  # fmt: skip
    ratio = (both.iloc[:, 0] / both.iloc[:, 1]).tail(36)
    return Picture(title=pair.says, x=[p.end_time.date() for p in ratio.index],
                   series={"Ratio": (100 * ratio / ratio.iloc[0]).round(1).tolist()})  # fmt: skip


OTHERS = ("ETH-USD", "BNB-USD", "SOL-USD", "XRP-USD", "ADA-USD", "DOGE-USD", "LTC-USD")
SHARE = "crypto.btc_share"
CRYPTO_NAMES = {"trend": "Bitcoin's trend", "others": "Other coins", "dominance": "Bitcoin's share",
                "funding": "Cost of borrowing to buy", "depth": "Distance from the high",
                "momentum": "Rise over 30 days"}  # fmt: skip


class CryptoInput(Given):
    on: date | None = ON
    funding_rates: list[float] = Field(
        [], max_length=30,
        description="Funding rates of open-ended Bitcoin futures for each eight hours, as "
                    "fractions such as 0.0001, newest last, if you have them",
    )  # fmt: skip


@capability(
    id="macro.crypto_regime", service=SERVICE, title="Crypto regime",
    does="Scores whether the crypto market is taking risk or leaving it, 0 to 100",
    items=("skill:crypto-regime-analyzer", "X-DIV-14", "X-AT-037"), example={},
)  # fmt: skip
def crypto(ctx: Context, given: CryptoInput) -> Answer:
    last = over("CRYPTO", datetime.now(UTC))
    if given.on and given.on > last:
        raise CannotDo(f"{say_day(given.on)} is not over yet", "future_day")
    day = given.on or last
    held = {}
    for coin in ("BTC-USD", *OTHERS):
        rows = _closes(ctx, coin, day, "CRYPTO")
        if rows is not None and (day - rows.index[-1].date()).days <= 1:
            held[coin] = rows
    if "BTC-USD" not in held:
        why = []
        try:
            index_rows(ctx, "BTC-USD", day, DAYS, "CRYPTO")
        except DataGap as gap:
            why.append(gap)
        raise CannotDo(f"Bitcoin's daily price for {say_day(day)} is missing: {next_step(why)}",
                       "old_prices", "missing")  # fmt: skip
    bitcoin = held["BTC-USD"]
    others = {n: c for n, c in held.items() if n != "BTC-USD"}
    trend = regimes.bitcoin_trend(bitcoin)
    share = as_series(points(ctx, SHARE, day))
    parts: dict[str, Part] = {
        "trend": trend, "others": regimes.other_coins(others),
        "dominance": regimes.dominance(share if len(share) else None, (trend.score or 0) >= 60),
        "funding": regimes.funding(given.funding_rates), "depth": regimes.depth(bitcoin),
        "momentum": regimes.momentum(held),
    }  # fmt: skip
    found = regimes.crypto(parts)
    missing = [n for n, p in parts.items() if p.score is None]
    if found is None:
        typed = ", and type the funding rates into the form" if "funding" in missing else ""
        raise CannotDo("too little is known for a score, with no reading for "
                       f"{', '.join(CRYPTO_NAMES[n].lower() for n in missing)}: see on the page "
                       f"Sources which source gives such prices{typed}", "too_few_parts",
                       "missing")  # fmt: skip
    score, zone = found
    return Answer(
        headline=f"Crypto on {say_day(day)}: {zone.lower()}, {score} of 100"
                 f"{from_parts(parts, CRYPTO_NAMES)}.",
        facts=[Fact(label="Score", value=score, how="weighted average of the parts"),
               Fact(label="State", value=zone),
               Fact(label="Bitcoin", value=round(float(bitcoin.iloc[-1]), 2), unit="USD")],
        tables=[Table(title="Parts", columns=["Part", "Score", "Weight", "What it says"],
                      units=["", "", "%", ""],
                      rows=[[CRYPTO_NAMES[n], p.score, round(100 * regimes.CRYPTO_WEIGHTS[n]),
                             p.says] for n, p in parts.items()])],
        charts=[Picture(title="Bitcoin", unit="USD", x=list(bitcoin.tail(250).index.date),
                        series={"Close": bitcoin.tail(250).round(2).tolist()})],
        notes=["Limits of the original method; nobody has tested them on later years.",
               f"The other coins are {', '.join(c.split('-')[0] for c in OTHERS)}: the largest of "
               "today, so the past looks better than it was.",
               *([f"Not known: {', '.join(CRYPTO_NAMES[n].lower() for n in missing)}. The others "
                  "count for more. You can save Bitcoin's share of the market as "
                  f"{SHARE}."] if missing else []),
               "Gains on crypto are taxed at a flat 30% in India and losses cannot be set off."],
        as_of=day, market="CRYPTO", status="partial" if missing else "ok",
        reason_code="part_missing" if missing else "",
        data={"day": day, "score": score, "zone": zone,
              "parts": {n: p.score for n, p in parts.items()}},
    )  # fmt: skip
