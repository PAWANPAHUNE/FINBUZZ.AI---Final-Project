"""Official Indian statistics from the ministry's open interface."""

from __future__ import annotations

from datetime import date, timedelta

from finbuzz.data.adapters import adapter
from finbuzz.data.found import Ask, FigureRow, Found, broken, not_there
from finbuzz.data.outside import Outside

HOST = "https://api.mospi.gov.in/api"
MONTHS = {date(2000, n, 1).strftime("%B"): n for n in range(1, 13)}
# Days after the end of the period when the figure is surely out. The interface gives no day.
CPI_LATE, IIP_LATE, GDP_LATE = 20, 45, 65
NEW_CPI_FROM = date(2026, 1, 31)
"""The first month whose inflation was published on the 2024 base."""
QUARTER_ENDS = {"Q1": (0, 6, 30), "Q2": (0, 9, 30), "Q3": (0, 12, 31), "Q4": (1, 3, 31)}


def month_end(year: int, month: int) -> date:
    return date(year + month // 12, month % 12 + 1, 1) - timedelta(1)


def _rows(reply, what: str) -> list[dict]:
    raw = reply.json()
    if not isinstance(rows := raw.get("data"), list):
        raise broken(f"the {what} reply has no list of rows")
    if not rows:
        raise not_there(f"it returned no {what}")
    return rows


def _point(name: str, end: date, value: object, unit: str, late: int, period: str = "month"):
    return FigureRow(
        market="", subject=name, name=name, period=period, period_end=end, value=float(str(value)),
        unit=unit, known_on=min(end + timedelta(late), date.today()), guessed=True,
    )  # fmt: skip


def _monthly(rows: list[dict], names: dict[str, tuple[str, str]], late: int) -> list[FigureRow]:
    """`names`: their column -> our series and its unit."""
    found = []
    for row in rows:
        try:
            end = month_end(int(row["year"]), MONTHS[row["month"]])
            for column, (name, unit) in names.items():
                if row[column] not in (None, ""):
                    found.append(_point(name, end, row[column], unit, late))
        except (KeyError, ValueError) as error:
            raise broken(f"a monthly row has lost a part ({type(error).__name__})") from None
    return found


@adapter("mospi", "cpi")
def cpi(ask: Ask, web: Outside) -> Found:
    """Inflation as published: on the 2012 base to December 2025, then on the 2024 base. The two
    index levels cannot be joined, so each has a name of its own."""
    old = web.get(
        f"{HOST}/cpi/getCPIIndex",
        {"base_year": 2012, "series": "Current", "state_code": 99, "sector_code": 3,
         "group_code": 0, "limit": 200, "Format": "JSON"},
    )  # fmt: skip
    new = web.get(
        f"{HOST}/cpi/getCPIData",
        {"base_year": 2024, "series": "Current", "state_code": 1, "sector_code": 3,
         "division_code": 0, "limit": 100, "Format": "JSON"},
    )  # fmt: skip
    return Found(figures=read_cpi(_rows(old, "inflation"), _rows(new, "inflation"), ""))


@adapter("mospi", "food_cpi")
def food_cpi(ask: Ask, web: Outside) -> Found:
    old = web.get(
        f"{HOST}/cpi/getCPIIndex",
        {"base_year": 2012, "series": "Current", "state_code": 99, "sector_code": 3,
         "group_code": 7, "limit": 200, "Format": "JSON"},
    )  # fmt: skip
    new: list[dict] = []
    month, last = NEW_CPI_FROM, date.today()
    while month < last:
        asked = {"base_year": 2024, "series": "Current", "state_code": 1, "sector_code": 3,
                 "division_code": 1, "year": month.year, "month_code": month.month, "limit": 100,
                 "Format": "JSON"}  # fmt: skip
        rows = web.get(f"{HOST}/cpi/getCPIData", asked).json().get("data") or []
        new += [r for r in rows if r.get("code") == "01.1"]
        month = month_end(month.year + month.month // 12, month.month % 12 + 1)
    return Found(figures=read_cpi(_rows(old, "food inflation"), new, "food_"))


def read_cpi(old: list[dict], new: list[dict], food: str) -> list[FigureRow]:
    yearly = {"inflation": (f"in.{food}cpi_yoy", "%")}
    index = f"in.{food}cpi_index"
    found = _monthly(old, {**yearly, "index": (f"{index}_2012", "2012=100")}, CPI_LATE)
    fresh = _monthly(new, {**yearly, "index": (f"{index}_2024", "2024=100")}, CPI_LATE)
    # The new base also gives rates for months first published on the old one. Those stay.
    held = {(f.name, f.period_end) for f in found}
    return found + [f for f in fresh if (f.name, f.period_end) not in held]


@adapter("mospi", "iip")
def iip(ask: Ask, web: Outside) -> Found:
    found: list[FigureRow] = []
    for base in ("2011-12", "2022-23"):
        reply = web.get(
            f"{HOST}/iip/getIipData",
            {"base_year": base, "frequency": "Monthly", "type": "General", "limit": 200,
             "Format": "JSON"},
        )  # fmt: skip
        found += read_iip(_rows(reply, "industrial output"), base)
    newest = {(f.name, f.period_end): f for f in found}
    return Found(figures=list(newest.values()))


def read_iip(rows: list[dict], base: str) -> list[FigureRow]:
    names = {
        "growth_rate": ("in.iip_yoy", "%"),
        "index": (f"in.iip_index_{base.replace('-', '_')}", f"{base}=100"),
    }
    found = _monthly(rows, names, IIP_LATE)
    by_month = {(f.name, f.period_end): f for f in found}
    if len(by_month) != len(found):
        raise broken("the industrial output reply has two rows for one month")
    level = names["index"][0]
    return [f for f in found if not _against_the_base_year(f, by_month, level)]


def _against_the_base_year(row: FigureRow, by_month: dict, level: str) -> bool:
    """In the first year of a new base there is no index a year before. The interface then gives
    the index minus 100 as the rate, which is not a change in a year."""
    end = row.period_end
    now = by_month.get((level, end))
    if row.name != "in.iip_yoy" or now is None:
        return False
    if (level, month_end(end.year - 1, end.month)) in by_month:
        return False
    return abs(row.value - (now.value - 100)) < 0.05


@adapter("mospi", "gdp")
def gdp(ask: Ask, web: Outside) -> Found:
    reply = web.get(
        f"{HOST}/nas/getNASData",
        {"base_year": "2022-23", "series": "Current", "frequency_code": "Quarterly",
         "indicator_code": 5, "limit": 200, "Format": "JSON"},
    )  # fmt: skip
    return Found(figures=read_gdp(_rows(reply, "GDP")))


def read_gdp(rows: list[dict]) -> list[FigureRow]:
    """Growth is worked out here against the same quarter a year before."""
    levels: dict[tuple[str, date], float] = {}
    for row in rows:
        try:
            if row["unit"] != "₹ Crore":
                raise broken("GDP came in another unit than crore rupees")
            later, month, day = QUARTER_ENDS[row["quarter"]]
            end = date(int(row["year"][:4]) + later, month, day)
            levels["in.gdp_real", end] = float(row["constant_price"])
            levels["in.gdp_nominal", end] = float(row["current_price"])
        except (KeyError, ValueError, TypeError) as error:
            raise broken(f"a GDP row has lost a part ({type(error).__name__})") from None
    found = []
    for (name, end), value in levels.items():
        found.append(_point(name, end, value, "INR crore", GDP_LATE, "quarter"))
        before = levels.get((name, month_end(end.year - 1, end.month)))
        if before:
            growth = round((value / before - 1) * 100, 2)
            found.append(_point(f"{name}_yoy", end, growth, "%", GDP_LATE, "quarter"))
    return found
