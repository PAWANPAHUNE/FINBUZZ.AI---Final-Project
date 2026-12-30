"""Shares from a statement and the loss limits: only what changed since they came counts.

Made-up prices. Today is Wednesday 11 March 2026. Limits: account ₹10,00,000, 2% a day = ₹20,000,
5% a week, 8% a month.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from finbuzz import sandbox
from finbuzz.files import store as files
from finbuzz.services import saving
from finbuzz.services.risk import breaker

from .fake_data import FakeData, weekdays
from .service_help import decide, go_on, run_capability

pytestmark = pytest.mark.skipif(bool(sandbox.unavailable()), reason="needs the macOS sandbox")
TODAY = date(2026, 3, 11)


@pytest.fixture(autouse=True)
def wednesday(monkeypatch):
    for module in (saving, breaker):
        monkeypatch.setattr(module, "local_day", lambda market, at=None: TODAY)


@pytest.fixture
def do(db, founder, settings):
    def run(name: str, data, **given) -> dict:
        made = run_capability(db, founder, name, given, data=data)
        if made["status"] == "paused":
            decide(settings, db, founder, made)
            made = go_on(db, founder, made["id"], data=data)
        assert made["result"] and made["result"]["payload"], made["reason"]
        return made["result"]["payload"]

    return run


@pytest.fixture
def take(db, founder, settings, do):
    files.use(settings.finbuzz_data_dir)

    def save(data, rows: str, day: str = "11-03-2026", **given) -> str:
        text = f"Holdings as on {day}\nSymbol,ISIN,Quantity,Average Price (Rs)\n{rows}\n"
        file = str(files.save(db, founder, "made-up.csv", text.encode()).id)
        made = do("journal.from_file", data, file=file, **given)
        return made["data"]["ideas"][0]["id"]

    return save


def prices(before: float, now: float, *changes: tuple[date, float], symbol="OLDCO") -> FakeData:
    """`before` until yesterday, `now` today. `changes`: from a day on, another price."""
    fake = FakeData(today=TODAY)
    days = [d for d in weekdays(date(2025, 1, 1), 400) if d <= TODAY]
    closes = [now if d == TODAY else next((p for on, p in reversed(changes) if d >= on), before)
              for d in days]  # fmt: skip
    fake.share(symbol, start=days[0], closes=closes)
    return fake


def stop(do, data, **given) -> dict:
    return do("risk.loss_stop", data, **given)["data"]


@pytest.fixture
def limits(do):
    do("risk.set_limits", FakeData(today=TODAY), account=1_000_000)


def test_the_fall_of_the_day_of_the_statement_counts(do, take, limits):
    """100 x (1,300 - 1,050) = 25,000 today. The 85,000 of earlier years do not count."""
    data = prices(1300, 1050)
    take(data, "OLDCO,,100,2150")
    made = do("risk.loss_stop", data)
    assert made["data"]["losses"] == {"day": 25000, "week": 25000, "month": 25000}
    assert made["data"]["decision"] == "HALTED"
    assert any("statement" in n and "OLDCO" in n and "11 Mar 2026" in n for n in made["notes"])


def test_a_week_begins_with_the_statement_when_that_came_later(do, take, limits):
    """1,500 to Monday, 1,400 on Tuesday, 1,390 now. Statement of Tuesday: from Monday's close."""
    data = prices(1500, 1390, (date(2026, 3, 10), 1400))
    take(data, "OLDCO,,100,500", "10-03-2026")
    assert stop(do, data)["losses"] == {"day": 1000, "week": 11000, "month": 11000}


def test_held_since_an_earlier_day_counts_the_whole_period(do, take, limits):
    """Held since January: the week from Friday's close, the month from February's."""
    data = prices(1500, 1390, (date(2026, 3, 3), 1450), (date(2026, 3, 10), 1400))
    take(data, "OLDCO,,100,500", held_since="2026-01-05")
    assert stop(do, data)["losses"] == {"day": 1000, "week": 6000, "month": 11000}


def test_what_you_bought_this_week_counts_from_what_you_paid(do, take, limits):
    """You paid 1,400 on Tuesday, a price of that day, and it is 1,350 now."""
    data = prices(1500, 1350, (date(2026, 3, 10), 1400))
    take(data, "OLDCO,,100,1400", held_since="2026-03-10")
    assert stop(do, data)["losses"]["week"] == 5000


@pytest.mark.parametrize(("price", "loss"), [(1290, 1000), (1310, 0), (1000, 30000)])
def test_a_sale_counts_against_the_price_when_it_came(do, take, limits, price, loss):
    """Bought long ago at 2,150, at 1,300 when it came. The journal still says what you lost."""
    data = prices(1300, 1300)
    one = take(data, "OLDCO,,100,2150", "02-03-2026")
    sold = {"quantity": 100, "price": price, "day": "2026-03-11"}
    do("journal.exit", data, idea=one, deal=sold)
    made = stop(do, data)
    assert made["losses"]["day"] == loss
    assert made["decision"] == ("HALTED" if loss > 20000 else "TRADING_ALLOWED")
    result = do("journal.idea", data, idea=one)["data"]["idea"]["realised"]
    assert Decimal(str(result)) == (price - 2150) * 100


def test_an_old_gain_hides_no_loss_made_by_a_sale(do, take, limits):
    """Bought at 500, 1,300 when it came, sold at 1,050: 25,000 lost today, 55,000 made in all."""
    data = prices(1300, 1050)
    one = take(data, "OLDCO,,100,500", "02-03-2026")
    do("journal.exit", data, idea=one, deal={"quantity": 100, "price": 1050, "day": str(TODAY)})
    assert stop(do, data)["decision"] == "HALTED"


def test_shares_bought_later_keep_their_own_price(do, take, limits):
    """100 from the statement at 1,300 and 100 bought at 1,200: 1,250 on average. 50 are sold at
    1,240: 500 lost. The other 150 are at 1,240: 1,500 below it, and no fall since yesterday."""
    data = prices(1300, 1240, (date(2026, 3, 10), 1240))
    one = take(data, "OLDCO,,100,500", "02-03-2026")
    do("journal.entry", data, idea=one,
       deal={"quantity": 100, "price": 1200, "day": "2026-03-10"})  # fmt: skip
    do("journal.exit", data, idea=one, deal={"quantity": 50, "price": 1240, "day": str(TODAY)})
    made = stop(do, data)
    assert made["losses"]["day"] == 500
    # The month: 100 x (1,240 - 1,300) + 100 x (1,240 - 1,200) = -2,000.
    assert made["losses"]["month"] == 2000


def test_an_old_loss_is_no_loss_in_a_row(do, take, limits):
    data = prices(1300, 1300)
    for n in range(3):
        one = take(data, f"OLDCO,,{100 + n},2150", "02-03-2026")
        do("journal.exit", data, idea=one,
           deal={"quantity": 100 + n, "price": 1310, "day": "2026-03-10"})  # fmt: skip
    assert stop(do, data)["row"] == 0


def test_without_a_price_of_that_day_nothing_is_guessed(do, take, limits):
    data = FakeData(today=TODAY)
    data.share("OLDCO", start=TODAY, closes=[1300.0])
    take(data, "OLDCO,,100,2150")
    made = stop(do, data)
    assert made["decision"] == "REVIEW_REQUIRED" and made["losses"]["day"] is None
    assert any("OLDCO" in r and "statement" in r for r in made["reasons"])


def test_an_old_sale_without_a_price_blocks_nothing_later(do, take, limits, monkeypatch):
    """Sold in March without any price from before the statement. In April that is over."""
    data = FakeData(today=TODAY)
    data.share("OLDCO", start=TODAY, closes=[1300.0])
    data.share("NOW", price=100, days=300, start=date(2025, 6, 2))
    one = take(data, "OLDCO,,100,2150")
    do("journal.exit", data, idea=one, deal={"quantity": 100, "price": 1290, "day": str(TODAY)})
    assert stop(do, data)["decision"] == "REVIEW_REQUIRED"
    for module in (saving, breaker):
        monkeypatch.setattr(module, "local_day", lambda market, at=None: date(2026, 4, 15))
    data.today = date(2026, 4, 15)
    assert stop(do, data)["losses"] == {"day": 0, "week": 0, "month": 0}


def test_a_sale_from_a_statement_saves_no_wrong_stop(do, take, limits, owner):
    """A share of your own is sold with 25,000 lost, and one from the statement, at 1,000 when it
    came, for 30,000 more than that. In all 5,000 were made: no stop. Its result is told later."""
    data = prices(1000, 1300, symbol="OLDCO")
    data.share("MINE", start=date(2025, 1, 1), closes=[1000.0] * 310)
    old = take(data, "OLDCO,,100,2150", "02-03-2026")
    do("journal.exit", data, idea=old, deal={"quantity": 100, "price": 1300, "day": str(TODAY)})
    given = {"symbol": "MINE", "statement": "Mine", "planned_entry": 1000, "stop": 700}
    mine = do("journal.new_idea", data, **given)["data"]["id"]
    do("journal.entry", data, idea=mine, deal={"quantity": 100, "price": 1000, "day": "2026-03-10"})
    do("journal.exit", data, idea=mine, deal={"quantity": 100, "price": 750, "day": str(TODAY)})
    assert owner.execute("SELECT rule FROM risk_trips").fetchall() == []


def test_a_bonus_after_the_statement_is_still_asked_for(do, take, limits):
    data = prices(1600, 800)
    data._act("bonus", "OLDCO", TODAY, 2.0, "IN")
    take(data, "OLDCO,,100,750", "05-03-2026")
    assert any("split or bonus" in r for r in stop(do, data)["reasons"])


def test_a_bonus_in_the_statement_does_not_stop_the_look_back(do, take, limits):
    """1,600 before the bonus of August, 800 after it, 820 now. You paid 1,500, so 750 on the new
    count: 820 is 9.33% more."""
    data = prices(1600, 1640)
    data.split("OLDCO", date(2025, 8, 26), 2)
    one = take(data, "OLDCO,,200,750", held_since="2025-06-02")
    said = do("journal.look_back", data, idea=one)
    facts = {f["label"]: f["value"] for f in said["facts"]}
    assert facts["Best price while held"] == pytest.approx(9.33, abs=0.01), said["notes"]


def test_the_days_must_fit(db, founder, settings, take):
    data = prices(1300, 1300)
    with pytest.raises(AssertionError, match="did not buy"):
        take(data, "OLDCO,,100,2150", "02-03-2026", held_since="2026-03-05")
    with pytest.raises(AssertionError, match="02 Mar 2026"):
        take(data, "OLDCO,,100,2150", "02-03-2026", as_of="2026-03-05")
