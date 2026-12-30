"""Official US figures from the offices that publish them, without a key."""

from __future__ import annotations

import csv
import io
from datetime import date, datetime, timedelta

from finbuzz.data.adapters import adapter
from finbuzz.data.adapters.india import month_end
from finbuzz.data.found import Ask, FigureRow, Found, broken, not_there
from finbuzz.data.outside import Outside

FIRST_YEAR = 1990
YIELDS = {"3 Mo": "us.3m", "2 Yr": "us.2y", "5 Yr": "us.5y", "10 Yr": "us.10y", "30 Yr": "us.30y"}
BLS = {
    "CUUR0000SA0": ("us.cpi_index", "1982-84=100"),
    "LNS14000000": ("us.unemployment", "%"),
}
# Contract codes of the CFTC.
CONTRACTS = {
    "gold": "088691", "silver": "084691", "copper": "085692", "crude": "067651",
    "natgas": "023651", "dollar": "098662", "euro": "099741", "yen": "097741", "sp500": "13874A",
    "nasdaq100": "209742", "bitcoin": "133741", "ust10y": "043602", "wheat": "001602",
    "corn": "002602", "soybean": "005602", "cotton": "033661", "sugar": "080732",
    "coffee": "083731",
}  # fmt: skip
# Days after the report day when it is surely out: usually Friday, later around holidays.
COT_LATE, BLS_LATE, FUNDS_LATE = 7, 20, 4


def _figure(name: str, end: date, value: float, unit: str, late: int, period: str = "day",
            guessed: bool = True) -> FigureRow:  # fmt: skip
    return FigureRow(
        market="", subject=name, name=name, period=period, period_end=end, value=value, unit=unit,
        known_on=min(end + timedelta(late), date.today()), guessed=guessed,
    )  # fmt: skip


@adapter("treasury", "yields")
def yields(ask: Ask, web: Outside) -> Found:
    """One file for each year. A year that is over is asked for only when it is needed."""
    today = date.today()
    first = max((ask.start or today).year, FIRST_YEAR)
    found: list[FigureRow] = []
    for year in range(first, today.year + 1):
        reply = web.get(
            "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/"
            f"daily-treasury-rates.csv/{year}/all",
            {"type": "daily_treasury_yield_curve", "field_tdr_date_value": year, "_format": "csv"},
        )
        found += read_yields(reply.text())
    return Found(figures=found)


def read_yields(text: str) -> list[FigureRow]:
    rows = list(csv.DictReader(io.StringIO(text)))
    if not rows or not {"Date", "10 Yr", "2 Yr"} <= rows[0].keys():
        raise broken("the yield file has other columns")
    found = []
    for row in rows:
        day = datetime.strptime(row["Date"], "%m/%d/%Y").date()
        for column, name in YIELDS.items():
            if row.get(column):
                # Published in the US afternoon: the next day in India.
                found.append(_figure(name, day, float(row[column]), "%", 1, guessed=False))
    return found


@adapter("cftc", "positions")
def positions(ask: Ask, web: Outside) -> Found:
    if ask.key not in CONTRACTS:
        raise not_there(f"{ask.key} is not a futures market we know")
    reply = web.get(
        "https://publicreporting.cftc.gov/resource/6dca-aqww.json",
        {"cftc_contract_market_code": CONTRACTS[ask.key], "$limit": 2000,
         "$order": "report_date_as_yyyy_mm_dd DESC"},
    )  # fmt: skip
    return Found(figures=read_positions(reply.json(), ask.key))


def read_positions(rows: list[dict], key: str) -> list[FigureRow]:
    """Large traders by group. `cot.gold` itself is what speculators hold net."""
    if not isinstance(rows, list) or not rows:
        raise not_there(f"it has no positions for {key}")
    found = []
    for row in rows:
        try:
            day = date.fromisoformat(row["report_date_as_yyyy_mm_dd"][:10])
            held = {
                side: float(row[f"{group}_positions_{way}_all"])
                for side, group, way in (
                    ("spec_long", "noncomm", "long"), ("spec_short", "noncomm", "short"),
                    ("comm_long", "comm", "long"), ("comm_short", "comm", "short"),
                    ("small_long", "nonrept", "long"), ("small_short", "nonrept", "short"),
                )
            }  # fmt: skip
            values = {
                f"cot.{key}": held["spec_long"] - held["spec_short"],
                f"cot.{key}.commercial_net": held["comm_long"] - held["comm_short"],
                f"cot.{key}.small_net": held["small_long"] - held["small_short"],
                f"cot.{key}.spec_long": held["spec_long"],
                f"cot.{key}.spec_short": held["spec_short"],
                f"cot.{key}.open_interest": float(row["open_interest_all"]),
            }
        except (KeyError, ValueError, TypeError) as error:
            raise broken(f"a positions row has lost a part ({type(error).__name__})") from None
        found += [_figure(n, day, v, "contracts", COT_LATE, "week") for n, v in values.items()]
    return found


@adapter("bls", "labor")
def labor(ask: Ask, web: Outside) -> Found:
    found: list[FigureRow] = []
    for code, (name, unit) in BLS.items():
        reply = web.get(f"https://api.bls.gov/publicAPI/v1/timeseries/data/{code}")
        found += read_labor(reply.json(), name, unit)
    return Found(figures=found)


def read_labor(raw: dict, name: str, unit: str) -> list[FigureRow]:
    try:
        rows = raw["Results"]["series"][0]["data"]
        points = [
            (month_end(int(r["year"]), int(r["period"][1:])), r["value"])
            for r in rows if r["period"] != "M13"
        ]  # fmt: skip
    except (KeyError, IndexError, TypeError, ValueError) as error:
        raise broken(f"the labour statistics have lost a part ({type(error).__name__})") from None
    # A dash stands for a month without a figure, such as October 2025.
    return [_figure(name, end, float(v), unit, BLS_LATE, "month") for end, v in points if v != "-"]


@adapter("nyfed", "funds")
def funds(ask: Ask, web: Outside) -> Found:
    reply = web.get("https://markets.newyorkfed.org/api/rates/unsecured/effr/last/500.json")
    return Found(figures=read_funds(reply.json()))


def read_funds(raw: dict) -> list[FigureRow]:
    try:
        return [
            _figure("us.fed_funds", date.fromisoformat(r["effectiveDate"]),
                    float(r["percentRate"]), "%", FUNDS_LATE)
            for r in raw["refRates"]
        ]  # fmt: skip
    except (KeyError, TypeError, ValueError) as error:
        raise broken(f"the overnight rate has lost a part ({type(error).__name__})") from None
