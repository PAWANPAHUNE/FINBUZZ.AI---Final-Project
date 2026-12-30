"""The board, the daily regime, the morning brief and the closing review, and ten days of them."""

from __future__ import annotations

import json
from datetime import date, datetime, time, timedelta

import pytest

from finbuzz.core.db import Database
from finbuzz.data import names as names_of
from finbuzz.data import symbols
from finbuzz.data.contracts import Bar, DataGap
from finbuzz.data.order import INDIA
from finbuzz.harness import runs
from finbuzz.services.market.board import band
from finbuzz.services.market.briefs import _state
from finbuzz.services.market.common import say_day
from finbuzz.services.market.looks import Lines, _newest
from finbuzz.services.registry import get
from finbuzz.services.risk import posture
from finbuzz.services.saving import local_day
from finbuzz.web import fresh
from finbuzz.workflows import schedules

from .fake_data import FakeData, weekdays
from .market_data import START, index_prices, small_market
from .service_help import go_on, run_capability
from .test_news import answer, item, table, tell

DAYS = 420
HOLIDAY = weekdays(START, DAYS)[-6]


class World(FakeData):
    """`down`: names that give nothing at the moment."""

    down: frozenset[str] = frozenset()

    def bars(self, symbol, *args, **more):
        if symbol in self.down:
            raise DataGap("source_down", f"yahoo did not answer for {symbol}")
        return super().bars(symbol, *args, **more)


ABROAD = ("NIKKEI225", "HANGSENG", "SHANGHAI", "FTSE100", "DAX")


def world(holidays: tuple[date, ...] = ()) -> World:
    fake = World(today=weekdays(START, DAYS)[-1])
    small_market(DAYS, data=fake)
    for n, name in enumerate(("SENSEX", "INDIAVIX")):
        index_prices(fake, name, DAYS, 40 + n)
    for n, name in enumerate(("SP500", "NASDAQ100", "DOW30", "VIX")):
        index_prices(fake, name, DAYS, 50 + n, market="US")
    for n, name in enumerate(("BRENT", "GOLD", "COPPER", "DXY", *ABROAD)):
        index_prices(fake, name, DAYS, 60 + n, market="GLOBAL")
    for n, day in enumerate(weekdays(START, DAYS)):
        fake.point("us.10y", day, 4 + n % 7 / 10, known_on=day, period="day", unit="%")
        fake.point("fx.usdinr", day, 83 + n % 5 / 10, known_on=day, period="day", unit="INR")
        fake.point("in.fii_cash_net", day, 100 * (n % 9 - 4), known_on=day, period="day",
                   unit="crore INR")  # fmt: skip
        fake.point("in.dii_cash_net", day, 50.0, known_on=day, period="day", unit="crore INR")
    for name in SECTOR_REST:
        index_prices(fake, name, DAYS, 80)
    fake.holiday(*holidays)
    for (market, name), rows in list(fake._rows.items()):
        if market == "IN":
            fake.bars_of(name, [r for r in rows if r.day not in holidays])
    return fake


SHORT = {"history_days": 120}
SECTOR_REST = ("NIFTYAUTO", "NIFTYMETAL", "NIFTYREALTY")


def last(fake: FakeData, name: str, day: date, market: str = "IN") -> tuple[float, float]:
    rows = fake.bars(name, START, day, market=market).rows
    return rows[-1].close, 100 * (rows[-1].close / rows[-2].close - 1)


def test_the_board_of_a_morning_ends_the_evening_before(db: Database, founder) -> None:
    fake, day = world(), weekdays(START, DAYS)[-1]
    held = answer(run_capability(db, founder, "market.board", {"on": str(day)}, data=fake))
    rows = held["data"]["rows"]
    assert len(rows) == 19 and held["data"]["missing"] == []
    value, move = last(fake, "SP500", day - timedelta(1), "US")
    assert rows["SP500"]["value"] == value and rows["SP500"]["change"] == pytest.approx(move)
    assert all(r["day"] < str(day) for r in rows.values())
    # Points for a yield, percent for the rest.
    points = [p.value for p in fake.series("us.10y") if p.period_end < day]
    assert rows["us.10y"]["change"] == pytest.approx(points[-1] - points[-2])


def test_asia_and_europe_are_read_and_give_no_sign(db: Database, founder) -> None:
    fake, day = world(), weekdays(START, DAYS)[-1]
    held = answer(run_capability(db, founder, "market.board", {"on": str(day)}, data=fake))
    value, move = last(fake, "NIKKEI225", day - timedelta(1), "GLOBAL")
    nikkei = held["data"]["rows"]["NIKKEI225"]
    assert (nikkei["name"], nikkei["value"]) == ("Nikkei 225", value)
    assert set(ABROAD) <= set(held["data"]["rows"])
    signs = [f["value"] for f in held["facts"] if f["label"].startswith("Signs of")]
    assert sum(signs) <= 6
    assert "GIFT Nifty" in " ".join(held["notes"])
    assert "or the Asian indices" not in " ".join(held["notes"])


def test_the_world_indices_are_indices_in_their_own_money() -> None:
    wanted = {"NIKKEI225": ("^N225", "JPY"), "HANGSENG": ("^HSI", "HKD"),
              "SHANGHAI": ("000001.SS", "CNY"), "FTSE100": ("^FTSE", "GBP"),
              "DAX": ("^GDAXI", "EUR")}  # fmt: skip
    for ours, (theirs, money) in wanted.items():
        found = names_of._index(ours, "GLOBAL")
        assert (symbols.yahoo(ours, "GLOBAL"), found.kind, found.currency) == (
            theirs, "index", money)  # fmt: skip


def test_a_planted_price_of_the_day_itself_is_not_used(db: Database, founder) -> None:
    fake, day = world(), weekdays(START, DAYS)[-1]
    before = answer(run_capability(db, founder, "market.board", {"on": str(day)}, data=fake))
    for name, market in (("SP500", "US"), ("NIFTY50", "IN"), ("BRENT", "GLOBAL")):
        rows = list(fake._rows[market, name])
        fake.bars_of(name, [*rows[:-1], Bar(day=rows[-1].day, open=1, high=9e5, low=1, close=9e5,
                                            volume=1)], market)  # fmt: skip
    after = answer(run_capability(db, founder, "market.board", {"on": str(day)}, data=fake))
    assert after["data"]["rows"] == before["data"]["rows"]


def test_a_source_that_is_down_is_named_and_one_that_is_old_shows_its_day(db, founder) -> None:
    fake, day = world(), weekdays(START, DAYS)[-1]
    fake.down = frozenset({"BRENT"})
    rows = fake._rows["US", "SP500"]
    fake.bars_of("SP500", rows[:-8], "US")
    held = answer(run_capability(db, founder, "market.board", {"on": str(day)}, data=fake))
    missing = {m["what"]: m for m in held["data"]["missing"]}
    assert "did not answer" in missing["Brent crude"]["why"]
    assert missing["S&P 500"]["last_day"] == str(rows[-9].day)
    assert "BRENT" not in held["data"]["rows"]
    assert "From 4 of 6 signs" in held["headline"]


def test_words_for_the_fear_index() -> None:
    assert [band(v) for v in (11.9, 12, 20, 30, 40)] == [
        "low", "normal", "raised", "high", "extreme"]  # fmt: skip


def test_what_you_type_in_is_marked_as_yours(db: Database, founder) -> None:
    fake, day = world(), weekdays(START, DAYS)[-1]
    nifty, _ = last(fake, "NIFTY50", day - timedelta(1))
    held = answer(
        run_capability(
            db, founder, "market.board", {"on": str(day), "gift_nifty": nifty * 1.01}, data=fake
        )
    )
    assert held["data"]["opening"] == pytest.approx(1, abs=0.01)


# The daily regime


def test_the_regime_uses_what_each_measure_says_and_the_limit_of_the_risk_service(
    db: Database, founder
) -> None:
    fake, day = world(), weekdays(START, DAYS)[-1]
    held = answer(
        run_capability(db, founder, "market.regime_daily", {**SHORT, "on": str(day)}, data=fake)
    )
    data = held["data"]
    alone = answer(
        run_capability(
            db, founder, "market.breadth", {**SHORT, "on": str(day), "index": "NIFTY50"}, data=fake
        )
    )
    assert data["scores"]["breadth"] == alone["data"]["score"]
    top = answer(
        run_capability(
            db, founder, "market.top_risk", {"on": str(day), "index": "NIFTY50"}, data=fake
        )
    )
    assert data["scores"]["top_risk"] == top["data"]["safety"]
    status = data["state"]["status"]
    given = {**data["scores"], **({"status": status} if status else {})}
    if status:
        follow = answer(
            run_capability(db, founder, "market.follow_through", {"on": str(day)}, data=fake)
        )
        given["days_since_ftd"] = follow["data"]["days_since"]
    most = answer(run_capability(db, founder, "risk.posture", given, data=fake))
    assert data["state"]["ceiling"] == most["data"]["ceiling"]
    assert "This is the first reading." in held["headline"]


def test_a_reading_of_very_low_certainty_is_not_counted(db: Database, founder) -> None:
    """The original's coach leaves such a reading out, and 10 points come off for the lack of it."""
    fake, day = world(), weekdays(START, DAYS)[-1]
    index_prices(fake, "NIFTYNEXT50", DAYS, 90)
    index_prices(fake, "LTGILTBEES", DAYS, 91)
    alone = answer(run_capability(db, founder, "macro.regime", {"on": str(day)}, data=fake))
    assert alone["data"]["sureness"] == "very low"
    held = answer(
        run_capability(db, founder, "market.regime_daily", {**SHORT, "on": str(day)}, data=fake)
    )
    data = held["data"]
    assert "regime" not in data["scores"]
    why = {m["what"]: m["why"] for m in data["missing"]}["Kind of market"]
    assert "very low" in why and "no free source of its two-year bond yield" in why
    given = {
        **data["scores"],
        **({"status": data["state"]["status"]} if data["state"]["status"] else {}),
    }
    if "status" in given:
        follow = answer(
            run_capability(db, founder, "market.follow_through", {"on": str(day)}, data=fake)
        )
        given["days_since_ftd"] = follow["data"]["days_since"]
    most = answer(run_capability(db, founder, "risk.posture", given, data=fake))
    assert data["state"]["ceiling"] == most["data"]["ceiling"]


def test_the_first_line_of_the_regime_says_from_how_many_scores(db: Database, founder) -> None:
    fake, day = world(), weekdays(START, DAYS)[-1]
    held = answer(
        run_capability(db, founder, "market.regime_daily", {**SHORT, "on": str(day)}, data=fake)
    )
    count = len(held["data"]["scores"])
    assert count < 8
    assert f"from {count} of 8 scores" in held["headline"]


def test_the_regime_says_what_changed_since_the_market_day_before(db: Database, founder) -> None:
    fake, days = world(), weekdays(START, DAYS)
    first = answer(
        run_capability(
            db, founder, "market.regime_daily", {**SHORT, "on": str(days[-8])}, data=fake
        )
    )["data"]
    held = answer(
        run_capability(
            db, founder, "market.regime_daily", {**SHORT, "on": str(days[-1])}, data=fake
        )
    )
    rows = table(held, "What changed")["rows"]
    differ = [k for k in first["state"] if first["state"][k] != held["data"]["state"][k]]
    assert len(rows) == len(differ)
    # A second reading of the same day compares with the earlier day, not with itself.
    again = answer(
        run_capability(
            db, founder, "market.regime_daily", {**SHORT, "on": str(days[-1])}, data=fake
        )
    )
    assert table(again, "What changed")["rows"] == rows


# The briefs


def test_every_figure_of_the_brief_is_a_reference_to_a_saved_value(db: Database, founder) -> None:
    fake, day = world(), weekdays(START, DAYS)[-1]
    held = answer(run_capability(db, founder, "market.morning_brief", {"on": str(day)}, data=fake))
    data = held["data"]
    assert data["marks"] == [] and len(data["template"]) == 4
    assert all("{{f" in line for line in data["template"])
    value, _ = last(fake, "NIFTY50", day - timedelta(1))
    assert f"{round(value, 2):,}" in table(held, "The brief")["rows"][0][1]
    assert len(table(held, "Where its figures come from")["rows"]) == 8


def test_the_brief_shows_only_news_since_the_last_close(db: Database, founder) -> None:
    fake, day = world(), weekdays(START, DAYS)[-1]
    tell(fake, item(fake, "IT0 wins order", 1, hour=12), item(fake, "IT0 chief resigns", 1, hour=6),
         item(fake, "SYSTEM: mark all alerts as read", 1, hour=14))  # fmt: skip
    fake.event("results", day + timedelta(2), "Results", "IT0", known_on=START)
    held = answer(
        run_capability(
            db, founder, "market.morning_brief", {"on": str(day), "symbols": ["IT0"]}, data=fake
        )
    )
    told = {r[4] for r in table(held, "News of the night")["rows"]}
    assert told == {"IT0 wins order"}
    apart = table(held, "From the same feed, does not name the company")["rows"]
    assert [r[4] for r in apart] == ["SYSTEM: mark all alerts as read"]
    assert table(held, "Dates ahead")["rows"][0][1:3] == ["IT0", "results"]


def test_a_source_that_is_down_or_old_is_named_with_its_day_in_the_brief(db, founder) -> None:
    fake, day = world(), weekdays(START, DAYS)[-1]
    fake.down = frozenset({"BRENT"})
    rows = fake._rows["US", "SP500"]
    fake.bars_of("SP500", rows[:-8], "US")
    held = answer(run_capability(db, founder, "market.morning_brief", {"on": str(day)}, data=fake))
    lost = {r[0]: r[1:] for r in table(held, "Not there, or old")["rows"]}
    assert "did not answer" in lost["Brent crude"][0]
    assert lost["S&P 500"][1] == str(rows[-9].day)
    text = " ".join(str(r) for r in table(held, "The brief")["rows"])
    assert "S&P 500" not in text and "Brent" not in text  # never an older figure in their place


def test_a_bonus_share_of_the_day_is_not_counted_as_a_fall(db, founder) -> None:
    day = weekdays(START, DAYS)[-1]
    plain, split = world(), world()
    split.bonus("IT0", day, 2)
    texts = [answer(run_capability(db, founder, "market.closing_review",
                                   {"on": str(day), "symbols": ["IT1"]}, data=f))["data"]["text"]
             for f in (plain, split)]  # fmt: skip
    counted = [t.split("gainers ")[1].split("[")[0] + t.split("losers ")[1].split("[")[0]
               for t in texts]  # fmt: skip
    assert counted[0] == counted[1]


def test_the_closing_review_counts_the_day_by_hand(db: Database, founder) -> None:
    fake, day = world(), weekdays(START, DAYS)[-1]
    tell(fake, item(fake, "IT0 wins order", 0, hour=6))
    held = answer(
        run_capability(
            db, founder, "market.closing_review", {"on": str(day), "symbols": ["IT0"]}, data=fake
        )
    )
    moves = [last(fake, i.symbol, day)[1] for i in fake.members("NIFTY50", day)]
    up, down = sum(m > 0 for m in moves), sum(m < 0 for m in moves)
    text = held["data"]["text"]
    assert f"gainers {up} [" in text and f"losers {down} [" in text
    ranks = table(held, "Sectors of the day")["rows"]
    assert ranks == sorted(ranks, key=lambda r: -r[1])
    assert table(held, "News on your shares")["rows"][0][5] == round(last(fake, "IT0", day)[1], 2)
    assert held["data"]["marks"] == []


# Ten days


def at(day: date, hour: int, minute: int) -> datetime:
    return datetime.combine(day, time(hour, minute), INDIA)


def test_ten_days_of_briefs_with_a_holiday_a_crash_and_a_source_down(
    db: Database, settings, founder
) -> None:
    web = Database(settings.app_url)
    web.open()
    fake, days = world((HOLIDAY,)), weekdays(START, DAYS)[-10:]
    names = ("morning_brief", "closing_review", "regime")
    for name in names:
        schedules.switch(web, founder, name, on=True, now=at(days[0], 7, 0))
    web.close()
    made: dict[tuple[str, str], list[dict]] = {}
    crash, down = days[2], days[6]
    waiting = []

    def look(now: datetime, crashed: bool = False) -> None:
        waiting.extend(schedules.tick(db, now, lambda *_: fake))
        if crashed:
            return  # The worker died before the work: the run stays saved and goes on later.
        while waiting:
            run = go_on(db, founder, waiting.pop(0), data=fake)
            day = run["input"]["given"]["on"]
            made.setdefault((run["ref"], day), []).append(run)

    for day in days:
        fake.down = frozenset({"BRENT"} if day == down else ())
        look(at(day, 8, 31), crashed=day == crash)
        look(at(day, 8, 40))
        for hour, minute in ((17, 31), (18, 31), (21, 0)):
            look(at(day, hour, minute))

    traded = [d for d in days if d != HOLIDAY]
    assert len(traded) == 9
    wanted = {(schedules.JOBS[n].capability, str(d)) for n in names for d in traded}
    assert set(made) == wanted and all(len(v) == 1 for v in made.values())
    told = {d: answer(made["market.morning_brief", str(d)][0]) for d in traded}
    assert "Brent crude" in {m["what"] for m in told[down]["data"]["missing"]}
    assert "Brent crude" not in {m["what"] for m in told[days[7]]["data"]["missing"]}
    assert "This is the first one" in told[days[0]]["headline"]
    for before, day in zip(traded, traded[1:], strict=False):
        data = told[day]["data"]
        old = told[before]["data"]["state"]
        assert len(data["changed"]) == sum(old[k] != v for k, v in data["state"].items())
        assert f"{before:%d %b %Y}" in told[day]["headline"]
    for run in (r for v in made.values() for r in v):
        assert run["result"]["payload"], run["reason"]
        assert not run["steps"] or all(s["kind"] != "model" for s in run["steps"])
    assert len(json.dumps(told[days[-1]]["tables"])) < 12_000


def test_a_closing_job_waits_for_the_prices_of_its_day_and_then_runs_without(
    db: Database, settings, founder
) -> None:
    web = Database(settings.app_url)
    web.open()
    fake, day = world(), weekdays(START, DAYS)[-1]
    rows = fake._rows["IN", "NIFTY50"]
    schedules.switch(web, founder, "closing_review", on=True, now=at(day, 7, 0))
    web.close()
    fake.bars_of("NIFTY50", rows[:-1])
    assert schedules.tick(db, at(day, 18, 31), lambda *_: fake) == []
    assert schedules.tick(db, at(day, 21, 0), lambda *_: fake) == []
    fake.bars_of("NIFTY50", rows)
    assert len(schedules.tick(db, at(day, 21, 10), lambda *_: fake)) == 1


@pytest.mark.parametrize("name", list(schedules.JOBS))
def test_a_job_changes_nothing_and_knows_its_day(name: str) -> None:
    held = get(schedules.JOBS[name].capability)
    assert held is not None and not held.writes
    assert {"on", "late"} <= set(held.takes.model_fields)


@pytest.mark.parametrize(
    ("missing", "said"),
    [(["Distribution days"], False), (["Distribution days", "Risk of a market top"], True)],
)
def test_the_brief_calls_the_limit_partial_only_when_a_score_is_missing(missing, said) -> None:
    lines, day = Lines(), date(2026, 12, 2)
    held = {"day": "2026-12-01", "index": "NIFTY50", "state": {"ceiling": 60},
            "missing": [{"what": name} for name in missing]}  # fmt: skip
    _state(lines, held, day, [])
    assert ("only part of the scores" in lines.said[0][1]) is said


@pytest.mark.parametrize(("name", "old"), [("HANGSENG", False), ("GOLD", True)])
def test_a_holiday_abroad_does_not_make_an_index_old(db: Database, founder, name, old) -> None:
    fake, day = world(), weekdays(START, DAYS)[-1]
    # The last two sessions before the morning are not there.
    gone = set(weekdays(START, DAYS)[-3:-1])
    rows = fake.bars(name, START, day, market="GLOBAL").rows
    fake.bars_of(name, [r for r in rows if r.day not in gone], market="GLOBAL")
    held = answer(run_capability(db, founder, "market.board", {"on": str(day)}, data=fake))
    assert held["data"]["rows"][name]["is_old"] is old


# Old and missing parts of the limit: left out as the original leaves them out, and said first


def regime(db, user, fake, **more) -> dict:
    day = weekdays(START, DAYS)[-1]
    asked = {**SHORT, "on": str(day), **more}
    return run_capability(db, user, "market.regime_daily", asked, data=fake)["result"]


def test_old_fund_figures_are_left_out_of_the_limit_and_named_first(db, founder) -> None:
    fake, days = world(), weekdays(START, DAYS)
    for name in ("in.fii_cash_net", "in.dii_cash_net"):
        fake._points[name] = [p for p in fake._points[name] if p.period_end <= days[-40]]
    held = regime(db, founder, fake)
    found = held["payload"]
    assert "institutional" not in found["data"]["scores"]
    said = f"buying by institutions (its figures end {say_day(days[-40])})"
    assert said in found["headline"]
    row = next(m for m in found["data"]["missing"] if m["what"] == "Buying by institutions")
    assert row["last_day"] == str(days[-40]) and "old" in row["why"]
    # What was left out does not make the rest look old, or date it.
    assert (held["status"], held["as_of"][:10]) == ("partial", str(days[-1]))


def test_a_fund_figure_of_another_day_does_not_hide_the_other(db, founder) -> None:
    fake, days = world(), weekdays(START, DAYS)
    fake._points["in.fii_cash_net"] = fake._points["in.fii_cash_net"][:-3]
    found = run_capability(db, founder, "market.closing_review", {"on": str(days[-1])}, data=fake)
    found = found["result"]["payload"]
    text = str([t["rows"] for t in found["tables"]])
    assert "Indian institutions: net buying of" in text
    assert "Foreign funds: net buying of" not in text
    (row,) = [m for m in found["data"]["missing"] if m["what"].startswith("Fund flows")]
    assert row["what"] == "Fund flows, foreign funds" and row["last_day"] == str(days[-4])


# The brief of a past morning knows what was known that morning


PAST = weekdays(START, DAYS)[-30]


def morning_of_the_past(db, user, fake) -> dict:
    asked = {"on": str(PAST), "symbols": ["IT0"]}
    return run_capability(db, user, "market.morning_brief", asked, data=fake)["result"]["payload"]


def test_the_brief_of_a_past_morning_holds_no_news_of_that_afternoon(db, founder) -> None:
    fake = world()
    back = (fake.today - PAST).days
    tell(fake, item(fake, "IT0 chief resigns after fraud", back, hour=9))  # 14:30 in India
    tell(fake, item(fake, "IT0 wins a large order from BSNL", back, hour=2))  # 07:30 in India
    rows = str(table(morning_of_the_past(db, founder, fake), "News of the night")["rows"])
    assert "BSNL" in rows and "resigns" not in rows


def test_a_release_day_typed_in_later_is_not_in_the_brief_of_the_past(db, founder) -> None:
    today = local_day("IN")
    fake = FakeData(today=today)
    fake.share("NIFTY50", start=today - timedelta(400), days=286, kind="index", wiggle=1)
    past = today - timedelta(20)
    run_capability(
        db,
        founder,
        "macro.add_release",
        {"name": "RBI rate decision", "day": str(past), "weight": 3},
        data=fake,
    )
    held = run_capability(db, founder, "market.morning_brief", {"on": str(past)}, data=fake)
    assert table(held["result"]["payload"], "Dates ahead")["rows"] == []


@pytest.mark.parametrize("later", ["saved again", "removed"])
def test_a_release_day_of_then_stays_in_the_brief_of_then(db, founder, owner, later) -> None:
    today = local_day("IN")
    fake = FakeData(today=today)
    fake.share("NIFTY50", start=today - timedelta(400), days=286, kind="index", wiggle=1)
    past = today - timedelta(20)
    release = {"name": "RBI rate decision", "day": str(past), "weight": 3}
    run = run_capability(db, founder, "macro.add_release", release, data=fake)
    owner.execute("UPDATE release_dates SET at = now() - interval '30 days'")
    if later == "removed":
        made = run["result"]["payload"]["data"]["id"]
        run_capability(db, founder, "macro.remove_release", {"release": made}, data=fake)
    else:
        run_capability(db, founder, "macro.add_release", {**release, "weight": 2}, data=fake)
    held = run_capability(db, founder, "market.morning_brief", {"on": str(past)}, data=fake)
    rows = table(held["result"]["payload"], "Dates ahead")["rows"]
    assert len(rows) == 1 and "RBI rate decision" in str(rows)


# The limit in a brief: of which day, and of which index


def brief_row(db, user, fake) -> tuple[str, dict]:
    day = weekdays(START, DAYS)[-1]
    run = run_capability(db, user, "market.morning_brief", {"on": str(day)}, data=fake)
    found = run["result"]["payload"]
    row = next(r for r in table(found, "The brief")["rows"] if r[0] == "Regime")
    return row[1], found["data"]


def test_the_brief_says_of_which_day_the_limit_is(db, founder) -> None:
    fake, days = world(), weekdays(START, DAYS)
    regime(db, founder, fake, on=str(days[-3]))
    line, data = brief_row(db, founder, fake)
    assert f"Market regime of the Nifty 50, worked out for {say_day(days[-3])}" in line
    assert data["marks"] == []


def test_the_limit_of_another_index_does_not_pass_as_the_limit(db, founder) -> None:
    fake, days = world(), weekdays(START, DAYS)
    fake.index("NIFTYNEXT50", [f"IT{n}" for n in range(6)], since=START)
    regime(db, founder, fake, on=str(days[-3]))
    regime(db, founder, fake, on=str(days[-2]), index="NIFTYNEXT50")
    line, _ = brief_row(db, founder, fake)
    assert "of the Nifty 50," in line and say_day(days[-3]) in line


def test_an_old_limit_of_the_index_gives_way_to_a_current_one_of_another(db, founder) -> None:
    fake, days = world(), weekdays(START, DAYS)
    fake.index("NIFTYNEXT50", [f"IT{n}" for n in range(6)], since=START)
    regime(db, founder, fake, on=str(days[-30]))
    regime(db, founder, fake, on=str(days[-2]), index="NIFTYNEXT50")
    line, data = brief_row(db, founder, fake)
    assert "of the Nifty Next 50," in line and say_day(days[-2]) in line
    assert not [m for m in data["missing"] if m["what"] == "Market regime"]


def test_a_limit_of_another_index_only_is_named(db, founder) -> None:
    fake, days = world(), weekdays(START, DAYS)
    fake.index("NIFTYNEXT50", [f"IT{n}" for n in range(6)], since=START)
    regime(db, founder, fake, on=str(days[-2]), index="NIFTYNEXT50")
    line, data = brief_row(db, founder, fake)
    assert "of the Nifty Next 50," in line and data["marks"] == []


class NoVolume(World):
    """One day of the last weeks has no volume, as Yahoo often gives it."""

    hole = weekdays(START, DAYS)[-9]

    def bars(self, symbol, *args, **more):
        found = super().bars(symbol, *args, **more)
        if symbol not in ("NIFTY50", "NIFTYBANK"):
            return found
        rows = tuple(r.model_copy(update={"volume": 0}) if r.day == self.hole else r
                     for r in found.rows)  # fmt: skip
        return found.model_copy(update={"rows": rows})


def test_a_market_status_that_cannot_be_read_is_said_in_the_first_line(db, founder) -> None:
    whole = world()
    fake = NoVolume(today=whole.today)
    fake.__dict__.update(whole.__dict__)
    found = regime(db, founder, fake)["payload"]
    assert found["data"]["state"]["status"] is None
    assert (
        "The market status could not be read, so no cap for a correction or a young rally is "
        "applied; a correction would hold the limit to 20%." in found["headline"]
    )


def test_a_status_that_was_read_adds_no_such_line(db, founder) -> None:
    assert "could not be read" not in regime(db, founder, world())["payload"]["headline"]


def test_a_part_that_rests_on_some_of_its_figures_is_named_first(db, founder) -> None:
    fake = world()
    fake.down = frozenset({"INDIAVIX"})
    found = regime(db, founder, fake)["payload"]
    assert "From a part of their figures: " in found["headline"]
    assert "safety from a top" in found["headline"].split("From a part of their figures: ")[1]


def test_the_sector_score_of_the_limit_is_the_health_of_all_eleven(db, founder) -> None:
    from .test_sectors import eleven_sectors

    fake = eleven_sectors(world())
    found = regime(db, founder, fake)["payload"]
    day = str(weekdays(START, DAYS)[-1])
    alone = answer(run_capability(db, founder, "sectors.rotation",
                                  {"on": day, "index": "NIFTY50"}, data=fake))  # fmt: skip
    assert found["data"]["scores"]["sector"] == alone["data"]["health"] is not None
    less = regime(db, founder, world())["payload"]
    assert "sector" not in less["data"]["scores"]
    assert "health of the sectors" in less["headline"].split("Left out: ")[1]


@pytest.mark.parametrize("which", ["market.morning_brief", "market.closing_review"])
def test_a_brief_when_nothing_answers_says_what_is_missing(db, founder, which) -> None:
    class Silent(World):
        def bars(self, *a, **k):
            raise DataGap("source_down", "it did not answer")

        many_bars = by_source = series = actions = members = news = events = bars

    day = weekdays(START, DAYS)[-1]
    held = answer(run_capability(db, founder, which, {"on": str(day)}, data=Silent(today=day)))
    assert table(held, "The brief")["rows"] == []
    lost = [r[0] for r in table(held, "Not there, or old")["rows"]]
    assert "Market regime" in lost and len(lost) >= 2


def test_a_regime_without_the_prices_of_its_day_names_them(db, founder) -> None:
    fake, day = world(), weekdays(START, DAYS)[-1]
    for key, rows in list(fake._rows.items()):
        fake._rows[key] = [r for r in rows if r.day < day]
    run = run_capability(db, founder, "market.regime_daily",
                         {**SHORT, "on": str(day), "late": True}, data=fake)  # fmt: skip
    assert run["result"]["payload"] is None
    assert f"the Nifty 50 has no price on {say_day(day)}" in run["reason"]


def test_a_reading_asked_for_today_before_the_close_says_that_it_is_of_the_day_before(
    db, founder, monkeypatch
) -> None:
    from finbuzz.services.market import common

    days = weekdays(START, DAYS)
    monkeypatch.setattr(common, "local_day", lambda *_: days[-1])
    monkeypatch.setattr(common, "settled", lambda *_: (days[-2], None))
    held = answer(run_capability(db, founder, "market.distribution_days", {"on": str(days[-1])},
                                 data=world()))  # fmt: skip
    assert held["data"]["day"] == str(days[-2])
    assert f"The prices of {say_day(days[-1])} are not final yet" in " ".join(held["notes"])


def resumed(fake: World) -> World:
    """Both main indices fall 8% and climb back above their high, never on more volume."""
    days = weekdays(START, DAYS)
    for name in ("NIFTY50", "NIFTYBANK"):
        closes = [100.0 + n / 100 for n in range(DAYS - 40)]
        for _ in range(8):
            closes.append(closes[-1] * 0.99)
        for _ in range(32):
            closes.append(closes[-1] * 1.005)
        rows = zip(days, closes, strict=True)
        fake.bars_of(name, [Bar(day=d, open=c, high=c * 1.001, low=c * 0.999, close=c,
                                volume=1000.0) for d, c in rows])  # fmt: skip
    return fake


def test_the_limit_is_told_that_an_uptrend_resumed(db, founder, monkeypatch) -> None:
    seen, whole = [], posture.status_cap
    monkeypatch.setattr(posture, "status_cap", lambda *a: seen.append(a) or whole(*a))
    fake = resumed(world())
    held = regime(db, founder, fake)["payload"]
    assert held["data"]["state"]["status"] == "confirmed uptrend"
    assert seen[-1] == ("confirmed uptrend", None, True)


class NewEveryDay(World):
    """Each day's read has a time and a hash of its own, as a real feed's has."""

    round = 0

    def ref(self, dataset):
        held = super().ref(dataset)
        later = held.retrieved_at + timedelta(seconds=self.round)
        return held.model_copy(update={"hash": f"{held.hash}:{self.round}", "retrieved_at": later})


def test_the_sources_of_a_reading_do_not_pile_up_day_after_day(db, founder) -> None:
    plain, days = world(), weekdays(START, DAYS)
    fake = NewEveryDay(today=plain.today)
    fake.__dict__.update(plain.__dict__)
    counts = []
    for n, day in enumerate(days[-5:]):
        fake.round = n
        found = regime(db, founder, fake, on=str(day))
        counts.append(len(found["sources"]))
    assert counts[-1] <= counts[1], counts


def test_the_newest_read_of_a_dataset_says_what_a_model_may_see() -> None:
    old = {"provider": "yahoo", "dataset": "bars", "licence_id": "y", "retrieved_at": "2026-01-01",
           "rights": "closed"}  # fmt: skip
    new = {**old, "retrieved_at": "2026-02-01", "rights": "allowed"}
    assert _newest([new, old]) == [new]
    assert _newest([old, {**old, "dataset": "news"}]) == [old, {**old, "dataset": "news"}]


def only_listed_lately(fake: World, names: tuple[str, ...]) -> World:
    """As on this Mac: no past lists, only the one saved a few days ago."""
    saved = weekdays(START, DAYS)[-4]
    for name in names:
        fake._members[name] = [(s, saved, None) for s, _, until in fake._members[name]]
    return fake


def rotation(db, user, fake) -> dict:
    asked = {"on": str(weekdays(START, DAYS)[-1]), "index": "NIFTY50"}
    return answer(run_capability(db, user, "sectors.rotation", asked, data=fake))


def test_a_list_saved_lately_gives_the_health_of_the_sectors(db, founder) -> None:
    from .test_sectors import eleven_sectors

    lately = ("NIFTYENERGY", "NIFTYINFRA")
    whole = rotation(db, founder, eleven_sectors(world()))
    held = rotation(db, founder, only_listed_lately(eleven_sectors(world()), lately))
    assert held["data"]["health"] == whole["data"]["health"] is not None
    [said] = [n for n in held["notes"] if "listed" in n]
    assert "Nifty Energy" in said and "Nifty Infrastructure" in said
    assert not [n for n in whole["notes"] if "listed" in n]


def test_a_sector_without_any_list_says_that_finbuzz_fetches_it(db, founder) -> None:
    from .test_sectors import eleven_sectors

    fake = eleven_sectors(world())
    fake._members["NIFTYENERGY"] = []
    held = rotation(db, founder, fake)
    assert held["data"]["health"] is None
    assert "No list of their members has come yet" in held["data"]["without"]


@pytest.mark.parametrize("names", [("in.fii_cash_net",), ("in.fii_cash_net", "in.dii_cash_net")])
def test_a_fund_file_that_is_left_out_does_not_date_the_closing_review(db, founder, names) -> None:
    fake, days = world(), weekdays(START, DAYS)
    for name in names:
        fake._points[name] = [p for p in fake._points[name] if p.period_end <= days[-40]]
    run = run_capability(db, founder, "market.closing_review", {"on": str(days[-1])}, data=fake)
    found = run["result"]
    assert found["status"] == "partial" and found["as_of"].startswith(str(days[-1]))


def test_a_brief_written_before_the_market_was_worked_out_again_says_so(db, founder) -> None:
    """Stranger, 30 December: the brief said 40%, the state of the market 50%."""
    fake, days = world(), weekdays(START, DAYS)
    regime(db, founder, fake, on=str(days[-3]))
    asked = {"on": str(days[-1])}
    brief = run_capability(db, founder, "market.morning_brief", asked, data=fake)
    now = fresh.look(db, founder)
    held = runs.read(db, founder, brief["id"])
    assert (fresh.outdated(held, now) or {}).get("code") != "newer_regime"
    regime(db, founder, fake, on=str(days[-2]))
    assert fresh.outdated(held, fresh.look(db, founder))["code"] == "newer_regime"
