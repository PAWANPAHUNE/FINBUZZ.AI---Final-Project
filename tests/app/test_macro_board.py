"""The economy board: values as known on the day, their direction and what followed."""

from __future__ import annotations

from datetime import date, timedelta
from statistics import median

from finbuzz.core.db import Database
from finbuzz.core.identity import User

from .fake_data import FakeData, weekdays
from .market_data import START, index_prices
from .market_data import run_on_last_day as run_capability
from .test_market_breadth import answer

DAYS = 700


def month_ends(count: int) -> list[date]:
    first = date(2022, 1, 1)
    return [date(first.year + (n + 1) // 12, (n + 1) % 12 + 1, 1) - timedelta(1)
            for n in range(count)]  # fmt: skip


def economy() -> FakeData:
    fake = FakeData(today=weekdays(START, DAYS)[-1])
    index_prices(fake, "NIFTY50", DAYS, 1)
    for n, end in enumerate(month_ends(60)):
        if end + timedelta(12) <= fake.today + timedelta(40):
            fake.point("in.cpi_yoy", end, 5 + (n % 4) * 0.5, known_on=end + timedelta(12))
    fake.point("in.repo_rate", date(2025, 2, 7), 6.25, unit="%", period="point")
    fake.point("in.repo_rate", date(2025, 6, 6), 5.5, unit="%", period="point")
    return fake


def test_a_value_counts_from_its_publication_not_from_its_month(
    db: Database, founder: User
) -> None:
    fake = economy()
    # 2025-05-08 is before 12 May, when April's figure came out.
    found = answer(run_capability(db, founder, "macro.board", {"on": "2025-05-08"}, data=fake))
    cpi = found["data"]["figures"]["in.cpi_yoy"]
    assert (cpi["period"], cpi["known_on"]) == ("2025-03-31", "2025-04-12")
    assert found["data"]["figures"]["in.repo_rate"]["value"] == 6.25
    later = answer(run_capability(db, founder, "macro.board", {"on": "2025-05-13"}, data=fake))
    assert later["data"]["figures"]["in.cpi_yoy"]["period"] == "2025-04-30"


def test_missing_series_are_named(db: Database, founder: User) -> None:
    run = run_capability(db, founder, "macro.board", {}, data=economy())
    found = answer(run)
    assert run["result"]["status"] == "partial"
    assert "growth of the economy" in found["data"]["missing"]
    assert "growth of the economy" in " ".join(found["notes"])


def test_what_followed_is_counted_from_the_first_close_after_publication(
    db: Database, founder: User
) -> None:
    fake = economy()
    found = answer(run_capability(db, founder, "macro.board", {}, data=fake))
    row = next(r for t in found["tables"] if "three months" in t["title"] for r in t["rows"])
    rows = fake.bars("NIFTY50", START).rows
    known = [p for p in fake.series("in.cpi_yoy") if p.known_on <= fake.today]
    rising = known[-1].value > known[-2].value
    moves = []
    for one, two in zip(known, known[1:], strict=False):
        if (two.value > one.value) != rising or two.known_on < rows[0].day:
            continue
        after = [r.close for r in rows if r.day > two.known_on]
        if len(after) > 63:
            moves.append((after[63] / after[0] - 1) * 100)
    assert row[2] == len(moves) >= 8
    assert row[3] == round(median(moves), 1)


def test_an_american_index_level_becomes_a_yearly_change(db: Database, founder: User) -> None:
    fake = FakeData(today=weekdays(START, DAYS)[-1])
    index_prices(fake, "SP500", DAYS, 1, market="US")
    for n, end in enumerate(month_ends(40)):
        fake.point("us.cpi_index", end, 300 * 1.0025**n, known_on=end + timedelta(13), unit="")
    given = {"country": "US", "on": "2025-04-30"}
    found = answer(run_capability(db, founder, "macro.board", given, data=fake))
    assert found["data"]["figures"]["us.cpi_index"]["value"] == round((1.0025**12 - 1) * 100, 2)


def test_nothing_known_is_no_board(db: Database, founder: User) -> None:
    fake = FakeData(today=weekdays(START, 50)[-1])
    index_prices(fake, "NIFTY50", 50, 1)
    run = run_capability(db, founder, "macro.board", {}, data=fake)
    assert run["result"]["reason_code"] == "no_series"
