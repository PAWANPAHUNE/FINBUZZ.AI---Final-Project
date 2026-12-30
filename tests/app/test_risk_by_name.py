"""The risk services on a saved portfolio: the same figures as typed, and what it adds."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from finbuzz.core.db import Database

from .conftest import member
from .fake_data import FakeData, weekdays
from .portfolio_help import answer as say_yes
from .portfolio_help import facts, market, payload, saved, table
from .service_help import run_capability

HELD = [
    {"symbol": "INFY", "quantity": 10, "average_cost": 1400, "account": "Zerodha"},
    {"symbol": "HDFCBANK", "quantity": 20, "average_cost": 1500, "account": "Zerodha"},
    {"symbol": "SBIN", "quantity": 30, "account": "Upstox"},
]
USED = "Saved portfolio used"


@pytest.fixture
def web(settings):
    made = Database(settings.app_url)
    made.open()
    yield made
    made.close()


@pytest.fixture
def ask(db, founder):
    def run(name: str, data, **given) -> dict:
        return run_capability(db, founder, f"risk.{name}", given, data=data)

    return run


def near(value: object) -> object:
    """Sums in another order differ in the last digit of a computer."""
    if isinstance(value, dict):
        return {k: near(v) for k, v in value.items()}
    return round(value, 6) if isinstance(value, float) else value


def ago(days: int) -> date:
    return date.today() - timedelta(days)


@pytest.mark.parametrize("name", ["exposure", "moves", "days_to_exit"])
def test_a_saved_portfolio_gives_the_figures_of_the_same_holdings_typed(
    ask, db, founder, web, name
) -> None:
    data = market()
    saved(db, web, founder, data=data, holdings=HELD)
    typed = [{"symbol": h["symbol"], "quantity": h["quantity"]} for h in HELD]

    one = payload(ask(name, data, portfolio="Main"))
    other = payload(ask(name, data, holdings=typed))

    for part in ("values", "parts", "sectors", "volatility", "var", "beta", "days"):
        assert near(one["data"].get(part)) == near(other["data"].get(part)), part
    said = {f["label"]: f["value"] for f in one["facts"]}
    assert said[USED] == f"Main, version 1, counted on {date.today():%d %b %Y}"
    assert not any(f["label"] == USED for f in other["facts"])


@pytest.mark.parametrize("name", ["exposure", "moves", "days_to_exit", "crisis_replay"])
@pytest.mark.parametrize(
    ("given", "said"),
    [
        ({}, "type your holdings or choose a saved portfolio"),
        ({"portfolio": "Main", "holdings": [{"symbol": "INFY", "quantity": 1}]}, "one of the two"),
        ({"account": "Zerodha", "holdings": [{"symbol": "INFY", "quantity": 1}]}, "an account"),
    ],
)
def test_holdings_come_from_one_place(ask, name, given, said) -> None:
    with pytest.raises(ValueError, match=said):
        ask(name, market(), **given)


def test_exposure_uses_the_money_and_the_limits_of_the_portfolio(ask, db, founder, web) -> None:
    data = market()
    own = [{"what": "one_holding", "most": 45}, {"what": "group", "name": "banks", "most": 30},
           {"what": "symbol", "name": "INFY", "least": 40}]  # fmt: skip
    saved(db, web, founder, data=data, holdings=HELD, cash=20000, limits=own)

    run = ask("exposure", data, portfolio="Main")
    known = payload(run)["data"]

    prices = {s: data.bars(s, ago(10), adjusted=False).last.close
              for s in ("INFY", "HDFCBANK", "SBIN")}  # fmt: skip
    total = 20000 + 10 * prices["INFY"] + 20 * prices["HDFCBANK"] + 30 * prices["SBIN"]
    assert known["total"] == pytest.approx(total)
    assert facts(run)["Money not invested"] == "20000.00"
    broken = {(p["what"], p["name"]) for p in known["passed"] if p["whose"] == "yours"}
    assert broken == {("saved limit", "banks: at most 30%"), ("saved limit", "INFY: at least 40%")}
    # Banks are above the usual mark for a sector as well, and that is not called a limit of theirs.
    assert [p["whose"] for p in known["passed"] if p["what"] == "sector"] == \
        ["a usual mark, not yours"]  # fmt: skip
    assert payload(run)["headline"].startswith("2 of your limits are broken. 1 usual mark is")
    assert len(table(run, "Limits saved with the portfolio")) == 3

    typed = payload(ask("exposure", data, portfolio="Main", cash=0, most_position=10))
    assert typed["data"]["total"] == pytest.approx(total - 20000)
    assert sum(p["what"] == "holding" for p in typed["data"]["passed"]) == 3


def test_a_usual_mark_is_never_called_your_limit(ask) -> None:
    run = ask("exposure", FakeData(), holdings=[
        {"symbol": "INFY", "quantity": 1, "price": 100, "sector": "IT"},
        {"symbol": "ITC", "quantity": 1, "price": 100, "sector": "FMCG"},
    ])  # fmt: skip
    said = payload(run)["headline"]
    assert "of your limits" not in said and "you have set no limit of your own" in said


def test_one_account_and_an_earlier_day(ask, db, founder, web) -> None:
    data = market()
    first = [{"symbol": "INFY", "quantity": 1}]
    saved(db, web, founder, data=data, holdings=first, counted_on=str(ago(60)))
    saved(db, web, founder, data=data, holdings=HELD, cash=500, counted_on=str(ago(2)))

    one = ask("exposure", data, portfolio="Main", account="upstox")
    then = ask("exposure", data, portfolio="Main", on=str(ago(30)))

    assert list(payload(one)["data"]["values"]) == ["SBIN"] and payload(one)["data"]["cash"] == "0"
    old = data.bars("INFY", ago(60), ago(30), adjusted=False).last
    assert payload(then)["data"]["values"] == {"INFY": pytest.approx(old.close)}
    assert then["result"]["as_of"][:10] == str(old.day) and "version 1" in facts(then)[USED]


def fund_market() -> FakeData:
    data = market()
    days = [d for d in weekdays(ago(420), 400) if d <= date.today()]
    data.share("120503", start=days[0], closes=[1.0], kind="fund", name="Made-up Fund")
    data.fund("120503", [50 + n * 0.05 + (n % 5) * 0.2 for n in range(len(days))], start=days[0])
    return data


def test_a_fund_counts_with_its_own_values_and_is_not_sold_on_an_exchange(
    ask, db, founder, web
) -> None:
    data = fund_market()
    held = [*HELD, {"symbol": "120503", "quantity": 100}]
    saved(db, web, founder, data=data, holdings=held)

    share = ask("exposure", data, portfolio="Main")
    moves = ask("moves", data, portfolio="Main")
    sell = ask("days_to_exit", data, portfolio="Main")

    value = data.nav("120503", ago(10)).last.close * 100
    assert payload(share)["data"]["values"]["120503"] == pytest.approx(value)
    assert "120503" in payload(share)["data"]["not_verified"]
    assert payload(moves)["data"]["covered"] == 1 and payload(moves)["data"]["missing"] == {}
    assert any("pays money out" in n for n in payload(moves)["notes"])
    assert "120503" not in payload(sell)["data"]["days"]
    assert payload(sell)["headline"].endswith("without the funds.")
    assert sell["result"]["status"] == "ok"


LOST = {"name": "Unlisted Made-up Ltd", "quantity": 10, "price": 100}


def test_a_row_that_nobody_matched_counts_and_is_named(ask, db, founder, web) -> None:
    data = market()
    saved(db, web, founder, data=data, holdings=[*HELD, LOST, LOST])
    names = {"Unlisted Made-up Ltd (not matched)", "Unlisted Made-up Ltd (not matched) 2"}

    share = ask("exposure", data, portfolio="Main")
    moves = ask("moves", data, portfolio="Main")
    sell = ask("days_to_exit", data, portfolio="Main")

    assert names < set(payload(share)["data"]["values"])
    assert share["result"]["status"] == "partial"
    assert share["result"]["reason_code"] == "not_matched"
    assert set(payload(moves)["data"]["missing"]) == names
    assert set(payload(sell)["data"]["missing"]) == names


def test_a_holding_without_a_price_stops_the_sum(ask, db, founder, web) -> None:
    data = market()
    bare = {k: v for k, v in LOST.items() if k != "price"}
    saved(db, web, founder, data=data, holdings=[*HELD, bare])

    run = ask("exposure", data, portfolio="Main")

    assert run["result"]["payload"] is None and "Unlisted Made-up Ltd" in run["reason"]


def crash() -> FakeData:
    """OLD halves and the index falls by 30%. LATE, the fund and the ETF came after the fall."""
    data, start = FakeData(), date(2020, 1, 13)
    today = [d for d in weekdays(ago(60), 60) if d <= date.today()]
    count = sum((start + timedelta(n)).weekday() < 5 for n in range(71))
    for symbol, end, kind in (("OLD", 50, "share"), ("NIFTY50", 70, "index")):
        path = [100, 100, *(100 - (100 - end) * n / (count - 1) for n in range(2, count))]
        data.share(symbol, start=start, closes=path, kind=kind)
        late = data.share("X", start=today[0], closes=[100.0] * len(today))
        assert late
        data.bars_of(symbol, [*data._rows["IN", symbol], *data._rows["IN", "X"]])
    for symbol, kind in (("LATE", "share"), ("LATEETF", "etf")):
        data.share(symbol, start=today[0], closes=[100.0] * len(today), kind=kind)
    data.share("120503", start=today[0], closes=[1.0], kind="fund")
    fall = weekdays(start, count)
    data.fund("120503", [100 - 40 * n / (len(fall) - 1) for n in range(len(fall))], start=start)
    data._navs["120503"] += data._rows["IN", "X"]
    return data


def test_a_past_fall_on_a_saved_portfolio(ask, db, founder, web) -> None:
    data = crash()
    held = [{"symbol": s, "quantity": 10} for s in ("OLD", "LATE", "120503")]
    saved(db, web, founder, data=data, holdings=held)

    run = ask("crisis_replay", data, portfolio="Main", crisis="2020")
    [replay] = payload(run)["data"]["replays"]

    # OLD loses 500 and the fund about 400 by its own values, LATE 300 with the index in its place.
    assert replay["changes"]["OLD"] == [pytest.approx(-0.5), "its own prices"]
    assert replay["changes"]["120503"] == [pytest.approx(-0.4, abs=0.02), "its own prices"]
    assert replay["changes"]["LATE"] == [pytest.approx(-0.3), "index NIFTY50"]
    assert replay["with_stand_in"] == pytest.approx(-1200, abs=20)
    assert facts(run)[USED].startswith("Main, version 1")


def test_no_index_speaks_for_a_fund_that_came_later(ask, db, founder, web) -> None:
    data = crash()
    saved(db, web, founder, data=data,
          holdings=[{"symbol": s, "quantity": 10} for s in ("OLD", "LATEETF")])  # fmt: skip

    run = ask("crisis_replay", data, portfolio="Main", crisis="2020")
    [replay] = payload(run)["data"]["replays"]

    assert replay["unknown"] == ["LATEETF"] and replay["with_stand_in"] is None
    assert run["result"]["status"] == "partial"
    assert any("LATEETF" in n and "no index in its place" in n for n in payload(run)["notes"])
    assert "counting only what had a price then" in payload(run)["headline"]


def test_events_of_a_saved_portfolio_and_of_another_share(ask, db, founder, web) -> None:
    data = market()
    for symbol in ("INFY", "ITC", "SUNPHARMA"):
        data.event("results", date.today() + timedelta(3), "Results", symbol)
    saved(db, web, founder, data=data, holdings=[*HELD, LOST])

    run = ask("events", data, portfolio="Main", symbols=["ITC"])

    assert payload(run)["data"]["with_event"] == ["INFY", "ITC"]
    assert any("Unlisted Made-up Ltd" in n for n in payload(run)["notes"])
    assert facts(run)[USED].startswith("Main, version 1")


def test_the_center_shows_the_exposure_of_a_portfolio(ask, db, founder, web) -> None:
    data = market()
    saved(db, web, founder, data=data, holdings=HELD, cash=1000,
          limits=[{"what": "one_holding", "most": 30}])  # fmt: skip

    run = ask("center", data, portfolio="Main")

    known = payload(run)["data"]["exposure"]
    assert set(known["values"]) == {"INFY", "HDFCBANK", "SBIN"} and known["cash"] == "1000"
    assert facts(run)["Limits broken"] >= 1 and facts(run)["Usual marks exceeded"] == 1


def test_another_user_has_no_such_portfolio(db, founder, web, settings, owner) -> None:
    data = market()
    saved(db, web, founder, data=data, holdings=HELD)
    other = member(settings, owner, "other@example.com")

    for name in ("exposure", "moves", "days_to_exit", "crisis_replay", "events"):
        run = run_capability(db, other, f"risk.{name}", {"portfolio": "Main"}, data=data)
        assert run["reason"] == "there is no saved portfolio called Main", name


def test_a_deleted_portfolio_gives_nothing(ask, db, founder, web) -> None:
    data = market()
    saved(db, web, founder, data=data, holdings=HELD)
    gone = run_capability(db, founder, "portfolio.delete", {"name": "Main"}, data=data)
    say_yes(db, web, founder, gone, data=data)

    assert "no saved portfolio" in ask("exposure", data, portfolio="Main")["reason"]


# Your own limits against what you type


def _row(run: dict, title: str, name: str) -> list:
    return next(r for r in table(run, title) if name in str(r))


def test_a_number_of_holdings_is_no_percent_in_the_exposure(ask, db, founder, web) -> None:
    data = market()
    saved(db, web, founder, data=data, holdings=HELD, cash=100000,
          limits=[{"what": "number_of_holdings", "least": 10}])  # fmt: skip
    for name in ("exposure", "center"):
        run = ask(name, data, portfolio="Main")
        held = {t["title"]: t for t in payload(run)["tables"]}
        for title, one in held.items():
            for row in one["rows"]:
                if "number of holdings" in str(row):
                    assert "%" not in one["units"] and "holdings" in one["units"], (name, title)
        assert _row(run, "Numbers of holdings outside your limits", "number of holdings")[2] == 3


def test_typed_money_counts_for_the_saved_limits_too(ask, db, founder, web) -> None:
    """More money makes every part smaller, in the figures and in the limits."""
    data = market()
    own = [{"what": "symbol", "name": "INFY", "most": 10}, {"what": "one_holding", "most": 60}]
    saved(db, web, founder, data=data, holdings=HELD, limits=own)

    bare = ask("exposure", data, portfolio="Main")
    more = ask("exposure", data, portfolio="Main", cash=1_000_000)

    title = "Limits saved with the portfolio"
    assert _row(bare, title, "INFY")[1] == "broken" and _row(more, title, "INFY")[1] == "ok"
    part = payload(more)["data"]["parts"]["INFY"]
    assert float(_row(more, title, "INFY")[2]) == pytest.approx(part, abs=0.01)
    assert "inside all your limits" in payload(more)["headline"]


def test_typed_money_is_not_shared_out_among_several_portfolios(ask, db, founder, web) -> None:
    data = market()
    for name in ("Main", "Mother"):
        saved(db, web, founder, name, data=data, holdings=HELD,
              limits=[{"what": "symbol", "name": "INFY", "most": 90}])  # fmt: skip
    run = ask("exposure", data, portfolio="*", cash=1_000_000)
    assert "each portfolio is tested with the money saved with it" in \
        str(payload(run)["notes"]).casefold()  # fmt: skip


def test_a_looser_typed_mark_hides_no_saved_limit(ask, db, founder, web) -> None:
    data = market()
    saved(db, web, founder, data=data, holdings=HELD, limits=[{"what": "one_holding", "most": 20}])
    run = ask("exposure", data, portfolio="Main", most_position=90)
    assert _row(run, "Limits saved with the portfolio", "every single holding")[1] == "broken"
    assert payload(run)["headline"].startswith("1 of your limits is broken")
    assert _row(run, "Limits broken and marks exceeded", "every single holding")[3] == "20"


@pytest.mark.parametrize(
    ("own", "count"),
    [
        ({"what": "all_holdings", "least": 10, "most": 50}, 1),
        ({"what": "all_holdings", "most": 50}, 1),
        # Two of the three holdings are above it, and it is still one limit.
        ({"what": "one_holding", "most": 25}, 1),
    ],
)
def test_one_limit_counts_once(ask, db, founder, web, own, count) -> None:
    data = market()
    saved(db, web, founder, data=data, holdings=HELD, cash=1000, limits=[own])
    for name in ("exposure", "center"):
        run = ask(name, data, portfolio="Main")
        if name == "exposure":
            assert payload(run)["headline"].startswith(f"{count} of your limits is broken")
        else:
            assert facts(run)["Limits broken"] == count


def test_the_center_does_not_look_up_shares_of_another_market(ask, db, founder, web) -> None:
    data = market()
    start = date.today() - timedelta(60)
    data.share("AAPL", market="US", start=start, closes=[200.0] * 60)
    data.event("results", date.today() + timedelta(1), "Results", "AAPL")
    saved(db, web, founder, "Abroad", data=data, market="US",
          holdings=[{"symbol": "AAPL", "quantity": 1, "price": 200}])  # fmt: skip

    here = ask("center", data, portfolio="Abroad")
    there = ask("center", data, portfolio="Abroad", market="US")

    assert "of another market" in payload(here)["data"]["gaps"]["Exposure"]
    assert payload(here)["data"]["events"] is None and payload(here)["data"]["exposure"] is None
    assert payload(there)["data"]["exposure"]["symbols"] == ["AAPL"]
