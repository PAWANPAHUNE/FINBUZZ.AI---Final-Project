"""What a second reader found in the crowd services: a stop that is passed already, news without a
time, a file of trades read as positions, an index stop for a future, a margin nobody named."""

# ruff: noqa: F811
from __future__ import annotations

from datetime import date as D

import pytest

from finbuzz.data.contracts import Bar
from finbuzz.data.found import Problem
from finbuzz.data.nse_formats import read
from finbuzz.finance import crowds
from finbuzz.services.positioning import crowded, gate, india, markets, size
from finbuzz.services.positioning.news import News, days_for
from finbuzz.workflows.library import ready
from finbuzz.workflows.spec import BadWorkflow

from .fake_data import FakeData
from .test_positioning import (  # noqa: F401
    NEWS,
    TODAY,
    ask,
    fact,
    files,
    go,
    notes,
    prices,
    reports,
    today,
    world,
)


def head(result):
    return result["payload"]["headline"]


# A stop that the price has passed


def rises(data: FakeData, day: D, close: float) -> None:
    """After the turn of the week of 7 December, whose high of 2,100 is the stop."""
    rows = [r for r in data._rows["GLOBAL", "GOLD"] if r.day != day]
    rows.append(Bar(day=day, open=close, high=close, low=close, close=close, volume=1000))
    data.bars_of("GOLD", sorted(rows, key=lambda r: r.day), "GLOBAL")


def test_no_plan_when_the_price_has_gone_beyond_the_stop_since(db, founder, world):
    """The running week does not count for the signs, but its price does for the stop."""
    assert ask(db, founder, "gate", world, market="gold", news=NEWS)["payload"]["data"]["ready"]
    rises(world, D(2026, 12, 23), 2200)
    result = ask(db, founder, "gate", world, market="gold", news=NEWS)
    assert result["payload"]["data"]["verdict"] == "rejected"
    assert "gone beyond" in head(result) and "would sell" not in head(result)
    chart = ask(db, founder, "week_turn", world, market="gold", crowd="long")
    assert chart["payload"]["data"]["state"] == "no" and "gone beyond" in head(chart)
    rises(world, D(2026, 12, 23), 2099)
    assert ask(db, founder, "gate", world, market="gold", news=NEWS)["payload"]["data"]["ready"]


def bars(*days):
    return [Bar(day=d, open=10, high=11, low=9, close=c, volume=1) for d, c in days]


def test_a_week_is_over_on_saturday_where_nobody_trades_at_the_weekend():
    week = bars((D(2026, 12, 14), 10), (D(2026, 12, 18), 11))
    friday, saturday, monday = D(2026, 12, 18), D(2026, 12, 19), D(2026, 12, 21)
    assert crowds.weeks(week, friday, rests=True) == []
    assert [w.close for w in crowds.weeks(week, saturday, rests=True)] == [11]
    assert crowds.weeks(week, saturday) == [], "a coin trades on Sunday too"
    # The price of Friday is not there yet: the close would be that of another day.
    assert crowds.weeks(week[:1], saturday, rests=True) == []
    assert len(crowds.weeks(week[:1], monday, rests=True)) == 1


def test_a_young_share_has_no_high_of_a_year(db, founder):
    data = FakeData(today=TODAY)
    prices(data, "YOUNG", "IN")
    rows = [r for r in data._rows["IN", "YOUNG"] if r.day >= D(2026, 5, 11)]
    data.bars_of("YOUNG", rows, "IN")
    result = ask(db, founder, "week_turn", data, symbol="YOUNG", crowd="long")
    said = head(result) + str(result["payload"]["tables"])
    assert result["payload"]["data"]["state"] == "yes"
    assert "last year" not in said and "32 weeks known" in said, said


# News without a time


@pytest.mark.parametrize(("time", "market", "days"), [
    (None, "IN", [D(2026, 12, 4), D(2026, 12, 5)]),
    # An Indian day holds the afternoon in New York of the day before.
    (None, "US", [D(2026, 12, 3), D(2026, 12, 4)]),
    (None, "CRYPTO", [D(2026, 12, 3), D(2026, 12, 4)]),
    ("00:30", "US", [D(2026, 12, 3)]), ("10:00", "IN", [D(2026, 12, 4)]),
    # Gold settles at half past one in New York. At two its price may or may not hold the news.
    ("00:30", "GLOBAL", [D(2026, 12, 3), D(2026, 12, 4)]), ("23:00", "GLOBAL", [D(2026, 12, 4)]),
])  # fmt: skip
def test_the_days_on_which_news_may_first_show(time, market, days):
    assert days_for(News(day=D(2026, 12, 4), good_for="rise", what="x", time=time), market) == days


def test_news_without_a_time_never_prove_more_than_the_worse_day(db, founder):
    """Three decisions in the American afternoon: up 2% that day, then down 0.6% three times. By
    the day before, the crowd was paid; by the Indian day alone it would look like a failure."""
    data, close, made = FakeData(today=TODAY), 100.0, []
    from .fake_data import weekdays

    jumps = {D(2026, 11, 18), D(2026, 12, 2), D(2026, 12, 16)}
    after = 0
    for n, day in enumerate(weekdays(D(2026, 6, 1), 148)):
        if day >= TODAY:
            break
        after = 3 if day in jumps else after
        step = 0.02 if day in jumps else -0.006 if after else (0.006 if n % 2 else -0.0055)
        after -= day not in jumps and after > 0
        close *= 1 + step
        made.append(Bar(day=day, open=close, high=close, low=close, close=close, volume=1))
    data.bars_of("SPY", made, "US")
    given = {"symbol": "SPY", "exchange": "US", "crowd": "long"}
    lines = ["2026-11-19; rise; Rate cut{}", "2026-12-03; rise; Rate cut{}",
             "2026-12-17; rise; Rate cut{}"]  # fmt: skip
    timed = ask(db, founder, "news_reaction", data, **given,
                news="\n".join(x.format("; 00:30") for x in lines))  # fmt: skip
    bare = ask(db, founder, "news_reaction", data, **given,
               news="\n".join(x.format("") for x in lines))  # fmt: skip
    assert timed["payload"]["data"]["state"] == "no"
    assert bare["payload"]["data"]["state"] == "no"
    assert "both days" in notes(bare) and "both days" not in notes(timed)


# The files of the exchange

COLUMNS = ("Client Type,Future Index Long,Future Index Short,Future Stock Long,Future Stock Short,"
           "Option Index Call Long,Option Index Put Long,Option Index Call Short,"
           "Option Index Put Short\nFII,20000,180000,1,1,1,1,1,1\n")  # fmt: skip


def test_the_file_of_traded_contracts_is_not_taken_for_positions():
    """Both files have the same columns. Read as positions, the trades of a day turn the side."""
    title = '"Participant wise {} (no. of contracts) in Equity Derivatives as on Dec 24, 2026"\n'
    day = D(2026, 12, 24)
    kind, found = read(title.format("Open Interest") + COLUMNS, "fao_participant_oi_24122026.csv",
                       day)  # fmt: skip
    assert kind == "participants' open positions" and found.figures
    for text, name in (
        (title.format("Trading Volume") + COLUMNS, "fao_participant_vol_24122026.csv"),
        (title.format("Trading Volume") + COLUMNS, "saved_24122026.csv"),
        (COLUMNS, "fao_participant_vol_24122026.csv"), (COLUMNS, "saved_24122026.csv"),
    ):  # fmt: skip
        with pytest.raises(Problem) as refused:
            read(text, name, day)
        assert "open interest" in str(refused.value).lower(), name


def test_the_change_is_that_since_the_file_before(db, founder):
    data = FakeData(today=TODAY)
    files(data, [10 + 0.4 * n for n in range(260)])
    result = ask(db, founder, "india", data, group="fii")
    (told,) = [t for t in result["payload"]["tables"] if t["title"] == "The four groups"]
    assert "Change since the file before" in told["columns"]


# The size


def lots(db, founder, **given):
    return ask(db, founder, "futures_size", FakeData(today=TODAY),
               **({"contract": "nifty50", "account": 2_000_000} | given))  # fmt: skip


def test_a_stop_of_the_index_is_moved_to_the_future(db, founder):
    """Index 24,000 and its stop 24,200; the future stands at 24,150. When the index reaches the
    stop the future is near 24,350: 200 x 65 = 13,000 a lot and not 50 x 65 = 3,250."""
    given = {"short": True, "entry": 24150, "stop": 24200, "margin": 200000}
    result = lots(db, founder, **given, index_now=24000)
    assert fact(result, "Contracts") == 1 and fact(result, "Loss of one contract at the stop") == (
        13000)  # fmt: skip
    assert result["payload"]["data"]["stop"] == "24350" and "24,350" in notes(result)
    # Bought: on its last day the future is where the index is, so the wider distance counts.
    bought = lots(db, founder, entry=24150, stop=23800, margin=200000, index_now=24000)
    assert fact(bought, "Loss of one contract at the stop") == 350 * 65
    assert "near 23,950 if that is soon" in notes(bought)
    assert fact(lots(db, founder, **given), "Contracts") == 4, (
        "a stop of the future itself: 3,250 and about 880 of charges a lot, 20,000 may be lost"
    )


def test_the_first_line_says_that_no_margin_was_named(db, founder):
    bare = lots(db, founder, entry=24000, stop=23980)
    assert "margin" in head(bare) and bare["status"] == "partial"
    told = lots(db, founder, entry=24000, stop=23980, margin=250000)
    assert fact(told, "Contracts") == 8 and told["status"] == "ok" and "margin" not in head(told)


def test_the_first_line_says_that_a_world_contract_is_not_for_someone_in_india(db, founder):
    gold = lots(db, founder, contract="gold", entry=2300, stop=2290, usdinr=90, margin=1000,
                account=20_000_000)  # fmt: skip
    assert "lives in India" in head(gold)


# The gate and the flow


def test_the_price_of_a_fund_is_named_as_that_of_a_fund(db, founder):
    data = FakeData(today=TODAY)
    reports(data, "ust10y", [100_000 + 1000 * n for n in range(160)])
    prices(data, "IEF", "US", scale=0.05)
    result = ask(db, founder, "gate", data, market="ust10y", news=NEWS)
    assert result["payload"]["data"]["verdict"] == "ready"
    assert "IEF" in head(result) and "no stop for a contract" in head(result)


def test_news_and_an_entry_belong_to_a_market_that_is_named():
    flow = ready()["against-the-crowd-weekly"]
    for more in ({"news": NEWS}, {"entry": 2000}):
        with pytest.raises(BadWorkflow, match="market"):
            flow.read_inputs({"account": 100000} | more)
        assert flow.read_inputs({"account": 100000, "market": "gold"} | more)
    assert flow.read_inputs({"account": 100000})


def test_a_flow_that_ends_with_no_trade_is_whole(db, founder, world):
    run = go(db, founder, {"account": 100_000, "account_money": "USD", "market": "gold"}, world)
    result = run["result"]
    assert result["status"] == "ok", (result["reason_code"], result["payload"]["left_out"])
    assert result["payload"]["headline"] == next(
        p["headline"] for p in result["payload"]["parts"] if p["step"] == "gate")  # fmt: skip


def test_the_flow_hands_the_index_on_with_its_stop(db, founder):
    """The Nifty is judged by its index, and the size is that of a future."""
    data = FakeData(today=TODAY)
    files(data, [10 + 0.1 * n for n in range(260)])
    prices(data, "NIFTY50", "IN", scale=12)
    result = ask(db, founder, "gate", data, market="nifty50", news=NEWS)
    assert result["payload"]["data"]["index_now"] == 1955 * 12
    given = ready()["against-the-crowd-weekly"].model_dump()["steps"][2]["given"]
    assert given["index_now"] == "$gate.index_now" and given["margin"] == "$input.margin"


def test_modules_used_here_are_those_that_run():
    assert all((crowded, gate, india, markets, size))


def test_the_answer_says_which_week_is_left_out_after_a_holiday_friday(db, founder, monkeypatch):
    data = FakeData(today=D(2026, 12, 26))
    monkeypatch.setattr(markets, "local_day", lambda market: D(2026, 12, 26))
    prices(data, "RELIANCE", "IN")
    rows = data._rows["IN", "RELIANCE"]
    assert max(r.day for r in rows) == D(2026, 12, 23)
    thursday = Bar(day=D(2026, 12, 24), open=100, high=101, low=99, close=100, volume=1000)
    data.bars_of("RELIANCE", [*rows, thursday])
    result = ask(db, founder, "week_turn", data, symbol="RELIANCE", crowd="long")
    assert "The last price is of Thursday" in notes(result), notes(result)
