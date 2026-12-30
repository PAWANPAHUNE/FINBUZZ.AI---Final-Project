# ruff: noqa: F811
"""Short sales after a wild rise: the plan of the evening and the three signals of the day.

ALPHA stood at 100 for months and rose to 152 in five days. All prices are made up."""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest

from finbuzz import sandbox
from finbuzz.data.contracts import Bar, Slot
from finbuzz.services import saving
from finbuzz.services.charts import short
from finbuzz.upstream import source

from .fake_data import FakeData, weekdays
from .memory_help import home  # noqa: F401
from .research_help import do, rows, world  # noqa: F401

pytestmark = [
    pytest.mark.skipif(bool(sandbox.unavailable()), reason="needs the macOS sandbox"),
    pytest.mark.skipif(not source.HOME.is_dir(), reason="the original skills are not here"),
]
DAYS = weekdays(date(2025, 8, 25), 80)
EVE, DAY = DAYS[-1], date(2025, 12, 15)
RISE = [108, 117, 127, 139, 152]
SHARES = "Shares that rose far, best grade first"
SIGNALS, CAME = "The three signals", "What came after"
OWN = {"account": 1_000_000, "short_now": 0}
ASK = {**OWN, "symbols": ["ALPHA", "CALM"], "on": EVE.isoformat()}
CHECK = {**OWN, "symbol": "ALPHA", "on": DAY.isoformat()}


def rise(days: list[date] = DAYS, top: float = 160, volume: float = 3_000_000) -> list[Bar]:
    closes = [100.0] * (len(days) - 5) + RISE
    made = []
    for n, (day, close) in enumerate(zip(days, closes, strict=True)):
        before = closes[max(n - 1, 0)]
        wild = n >= len(days) - 5
        made.append(Bar(
            day=day, open=before, close=close, volume=volume * (5 if day == days[-1] else 1),
            high=close + 1 if wild else close + 0.5, low=before if wild else close - 0.5,
        ))  # fmt: skip
    return [*made[:-1], made[-1].model_copy(update={"high": top})]


def slots(*five: tuple, day: date = DAY, market: str = "IN") -> list[Slot]:
    """(open, high, low, close, volume) from the opening on."""
    start = datetime.combine(day, saving.OPENS[market], saving.ZONES[market])
    return [Slot(start=start + n * timedelta(minutes=5), open=o, high=h, low=lo, close=c, volume=v)
            for n, (o, h, lo, c, v) in enumerate(five)]  # fmt: skip


FALL = [
    (153, 156, 150, 151, 1000),
    (151, 153, 150.5, 152, 900),
    (152, 152, 148.5, 149, 1300),
    (149, 149, 145, 146, 1000),
    *[(146, 147, 145, 146, 500)] * 71,
]


@pytest.fixture
def market() -> FakeData:
    fake = FakeData(today=date(2025, 12, 31))
    fake.bars_of("ALPHA", rise())
    fake.bars_of("CALM", [Bar(day=d, open=100, high=101, low=99, close=100, volume=3_000_000)
                          for d in DAYS])  # fmt: skip
    fake.event("results", date(2025, 12, 19), "Results", "ALPHA", known_on=date(2025, 12, 1))
    fake.slots_of("ALPHA", slots(*FALL))
    return fake


def said(run: dict) -> dict:
    assert run["result"]["payload"], run["reason"]
    return run["result"]["payload"]


def test_the_plan_of_the_evening_by_hand(do, market):
    run = do("charts.short_plans", ASK, data=market)
    held = said(run)
    [row] = rows(run, SHARES)
    average = (15 * 100 + sum(RISE)) / 20
    assert row[0] == "ALPHA" and row[1] in ("A", "B") and row[3] == 152
    assert row[4] == 52  # 152 over the 100 of five days before
    assert row[5] == round(100 * (152 / average - 1), 2)
    assert row[7:9] == [round((5 * 100 + sum(RISE)) / 10, 2), round(average, 2)]
    assert row[9] == "nothing found" and "15 Dec 2025" in held["headline"]
    facts = {f["label"]: f["value"] for f in held["facts"]}
    assert facts["Most to lose on one trade"] == 5000 and facts["Largest position"] == 50_000
    [[why, count]] = rows(run, "Why the others do not fit")
    assert "did not rise enough" in why and count == 1
    assert held["data"]["why"]["CALM"].startswith("its price changed by 0.00% in five days")


def test_in_india_a_short_is_for_one_day_and_the_american_rule_is_not_used(do, market):
    fall = rise()
    fall[-1] = fall[-1].model_copy(update={"low": 120})  # 13.7% below the close before
    market.bars_of("ALPHA", fall)
    run = do("charts.short_plans", ASK, data=market)
    [row] = rows(run, SHARES)
    assert "best bid" not in row[9] and "10%" not in row[9]
    assert "same day" in " ".join(said(run)["notes"])
    assert row[-1].startswith("not known")


def test_in_america_a_fall_of_a_tenth_limits_the_next_day(do, market):
    fall = rise()
    fall[-1] = fall[-1].model_copy(update={"low": 120})
    market.bars_of("ACME", fall, "US")
    given = {**OWN, "symbols": ["ACME"], "on": EVE.isoformat(), "market": "US"}
    run = do("charts.short_plans", given, data=market)
    [row] = rows(run, SHARES)
    assert "best bid" in row[9] and "borrow" in row[11]
    assert "same day" not in " ".join(said(run)["notes"])


def test_futures_and_the_ban_list_say_whether_it_can_be_held_longer(do, market):
    market.options("ALPHA", EVE, 152, date(2025, 12, 30), [150], lot_size=500)
    [row] = rows(do("charts.short_plans", ASK, data=market), SHARES)
    assert row[-1] == "with futures, in lots of 500. The ban list of that day is not saved"
    market.event("fo_ban", DAY, "banned", "OTHER")
    [row] = rows(do("charts.short_plans", ASK, data=market), SHARES)
    assert row[-1] == "with futures, in lots of 500"
    market.event("fo_ban", DAY, "banned", "ALPHA")
    [row] = rows(do("charts.short_plans", ASK, data=market), SHARES)
    assert row[-1] == "no: new futures are banned on 15 Dec 2025"


def test_results_within_two_days_keep_it_out_and_an_unknown_day_is_asked(do, market):
    market._events = []
    run = do("charts.short_plans", ASK, data=market)
    assert rows(run, SHARES)[0][11] == "the day of its next results"
    assert "could not be checked" in said(run)["headline"]
    market.event("results", EVE + timedelta(2), "Results", "ALPHA", known_on=date(2025, 12, 1))
    run = do("charts.short_plans", ASK, data=market)
    assert rows(run, SHARES) == []
    assert "within two days" in said(run)["data"]["why"]["ALPHA"]


def test_a_date_of_results_nobody_knew_that_evening_is_not_used(do, market):
    market._events = []
    market.event("results", EVE + timedelta(2), "Results", "ALPHA", known_on=DAY)
    run = do("charts.short_plans", ASK, data=market)
    assert rows(run, SHARES)[0][11] == "the day of its next results"


def test_a_share_that_touched_its_limit_or_closed_strong_is_stopped(do, market):
    market.bars_of("ALPHA", rise(top=139 * 1.10))
    run = do("charts.short_plans", ASK, data=market)
    [row] = rows(run, SHARES)
    assert "could not buy it back" in row[9] and "highest price of the year" not in row[9]
    assert said(run)["headline"].startswith("0 of 2 shares")
    market.bars_of("ALPHA", rise(top=152.1))
    [row] = rows(do("charts.short_plans", ASK, data=market), SHARES)
    assert "highest price of the year" in row[9]


def test_a_month_of_history_is_too_little(do, market):
    market.bars_of("ALPHA", rise()[-30:])
    run = do("charts.short_plans", ASK, data=market)
    assert said(run)["data"]["why"]["ALPHA"] == "it has traded for less than 60 days"


def test_a_bonus_inside_the_window_changes_nothing(do, market):
    whole = said(do("charts.short_plans", ASK, data=market))["data"]["plans"]
    market.bonus("ALPHA", DAYS[-3], 2)
    held = said(do("charts.short_plans", ASK, data=market))["data"]["plans"]
    assert held[0]["score"] == pytest.approx(whole[0]["score"], abs=0.1)


def test_open_short_trades_must_be_said_and_can_use_everything_up(do, market):
    with pytest.raises(ValueError, match="short_now"):
        do("charts.short_plans", {**ASK, "short_now": None}, data=market)
    run = do("charts.short_plans", {**ASK, "short_now": 200_000}, data=market)
    assert run["result"]["payload"] is None and "already use all" in run["reason"]
    run = do("charts.short_plans", {**ASK, "short_now": 180_000}, data=market)
    facts = {f["label"]: f["value"] for f in said(run)["facts"]}
    assert facts["Largest position"] == 20_000


def test_the_three_signals_of_a_day_by_hand(do, market):
    run = do("charts.short_check", CHECK, data=market)
    first, red, average = rows(run, SIGNALS)
    # The third five minutes close at 149, below the 150 of the first, on 1.3 times its volume.
    ranges = [1.0] * 9 + [9, 10, 11, 13, 21]
    daily = sum(ranges) / 14
    assert first[1] == "signal in the five minutes to 09:30" and first[2] == 148.95
    assert first[3] == pytest.approx(156 + daily / 4, abs=0.01)
    assert first[4] == int(min(5000 / (first[3] - 148.95), 50_000 / 148.95))
    # The first red five minutes are the very first: low 150, high 156.
    assert red[1:4] == ["signal in the five minutes to 09:30", 149.95, 156]
    assert red[4] == int(min(5000 / 6.05, 50_000 / 149.95))
    assert average[2] is None
    came = rows(run, CAME)
    assert came[1][1:5] == [149.95, 146, "the last price", 3.95]
    assert came[1][5] == round(3.95 * red[4], 2)
    assert "2 of 3 signals" in said(run)["headline"]
    assert said(run)["charts"][0]["x"][0] == "09:15"


def test_the_failed_return_to_the_average_price_by_hand(do, market):
    # Average after each: 150, 149, 149.33, 149, 148.6. Below, back above, turned away, broken.
    market.slots_of("ALPHA", slots(
        (150, 151, 149, 150, 100), (150, 150, 147, 148, 100), (148, 151, 148, 150, 100),
        (150, 150.5, 147.5, 148, 100), (148, 148, 146, 147, 100)))  # fmt: skip
    average = rows(do("charts.short_check", CHECK, data=market), SIGNALS)[2]
    assert average[1:4] == ["signal in the five minutes to 09:40", 147.45, 151]


def test_the_stop_ends_the_trade_at_a_jump_for_the_worse_price(do, market):
    market.slots_of("ALPHA", slots(*FALL[:4], (159, 160, 158, 159, 900), *FALL[5:]))
    run = do("charts.short_check", CHECK, data=market)
    assert rows(run, CAME)[1][2:5] == [159, "the stop, by 09:40", -9.05]


def test_nobody_buys_at_the_lower_limit(do, market):
    low = 152 * 0.95
    market.slots_of("ALPHA", slots(*FALL[:2], (152, 152, low, low, 1300), *[(low,) * 4 + (10,)]))
    run = do("charts.short_check", CHECK, data=market)
    assert "usual lower limit" in rows(run, SIGNALS)[0][1]
    assert "nobody should have followed it" in said(run)["headline"]


def test_a_day_without_opening_volume_judges_only_what_it_can(do, market):
    market.slots_of("ALPHA", slots((153, 156, 150, 151, 0), *FALL[1:]))
    run = do("charts.short_check", CHECK, data=market)
    first, red, average = rows(run, SIGNALS)
    assert "no volume" in first[1] and "no volume" in average[1] and red[2] == 149.95
    assert run["result"]["reason_code"] == "volume_missing"


def test_a_missing_first_five_minutes_is_no_other_first(do, market):
    market.slots_of("ALPHA", slots(*FALL)[1:])
    run = do("charts.short_check", CHECK, data=market)
    assert "first five minutes have no price" in rows(run, SIGNALS)[0][1]
    assert "1 times five minutes have no price" in said(run)["headline"]


def test_late_in_the_day_a_short_cannot_be_worked_out(do, market):
    quiet = [(152, 153, 151, 152, 1000)] * 72
    market.slots_of("ALPHA", slots(*quiet, (152, 152, 148, 149, 2000)))
    run = do("charts.short_check", CHECK, data=market)
    assert "too late" in rows(run, SIGNALS)[0][1]


def test_a_calm_share_is_not_for_this_method(do, market):
    run = do("charts.short_check", {**CHECK, "symbol": "CALM"}, data=market)
    assert run["result"]["payload"] is None and "30.00% is needed" in run["reason"]


def test_the_american_day_starts_at_its_own_hour(do, market):
    market.bars_of("ACME", rise(), "US")
    market.slots_of("ACME", slots(*FALL, market="US"), "US")
    run = do("charts.short_check", {**CHECK, "symbol": "ACME", "market": "US"}, data=market)
    assert rows(run, SIGNALS)[0][1] == "signal in the five minutes to 09:45"


def test_the_floors_of_the_original_are_what_we_say(tmp_path):
    """The rupee floor is the dollar floor times ten, by dividing the shares traded by ten."""
    text = (source.HOME / "skills" / short.SKILL / "scripts/invalidation_rules.py").read_text()
    space: dict = {}
    exec(compile(text, "rules", "exec"), space)  # noqa: S102 - the pinned original
    floors = {name: v["min_adv_usd"] * short.IN_RUPEES
              for name, v in space["MODE_THRESHOLDS"].items()}  # fmt: skip
    assert floors == {"safe_largecap": 200_000_000, "classic_qm": 50_000_000}
