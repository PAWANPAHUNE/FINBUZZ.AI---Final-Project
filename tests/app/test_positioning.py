"""Crowds, news, the weekly chart, the gate, the size and the weekly flow, on made-up data."""

# ruff: noqa: F811
from __future__ import annotations

import random
from datetime import date as D
from datetime import timedelta

import pytest

from finbuzz.data.contracts import Bar
from finbuzz.harness import approvals, runs
from finbuzz.harness.engine import advance
from finbuzz.services.positioning import crowded, india, markets, size
from finbuzz.services.positioning.news import News, first_day
from finbuzz.workflows import engine
from finbuzz.workflows.library import ready

from .fake_data import FakeData, weekdays
from .fakes import Fake
from .original_scripts import original
from .service_help import run_capability
from .test_workflows import web  # noqa: F401

TODAY = D(2026, 12, 24)
NEWEST = D(2026, 12, 15)
"""A Tuesday. Its report came out on Friday the 18th."""
FALLS = {
    # Three times good news and a fall of three days; between them a high of 2100 that did not hold.
    D(2026, 11, 23): 2000, D(2026, 11, 24): 1995, D(2026, 11, 25): 1980, D(2026, 11, 26): 1960,
    D(2026, 11, 27): 1990, D(2026, 11, 30): 2000, D(2026, 12, 1): 2004, D(2026, 12, 2): 1990,
    D(2026, 12, 3): 1975, D(2026, 12, 4): 1964, D(2026, 12, 7): 2010, D(2026, 12, 8): 2005,
    D(2026, 12, 9): 2000, D(2026, 12, 10): 1985, D(2026, 12, 11): 1955, D(2026, 12, 14): 1950,
}  # fmt: skip
NEWS = "2026-11-24; rise; Central banks bought more; 15:00\n" \
    "2026-12-02; rise; Rate cut; 15:00\n2026-12-10; rise; War fears; 15:00"  # fmt: skip
"""Three in the afternoon in India: both markets show it on that same day."""


@pytest.fixture(autouse=True)
def today(monkeypatch):
    for module in (crowded, india, markets, size):
        monkeypatch.setattr(module, "local_day", lambda market: TODAY)


def prices(data: FakeData, symbol: str, market: str, scale: float = 1, flip: bool = False) -> None:
    made = []
    for n, day in enumerate(weekdays(D(2024, 6, 3), 670)):
        if day >= TODAY:
            break
        close = FALLS.get(day, 1955 if day > max(FALLS) else 2000 if n % 2 else 2008)
        high = 2100 if day == D(2026, 12, 7) else close
        low = close
        if flip:
            close, high, low = 1 / close, 1 / low, 1 / high
        made.append(Bar(day=day, open=close * scale, high=high * scale, low=low * scale,
                        close=close * scale, volume=1000))  # fmt: skip
    data.bars_of(symbol, made, market)


def reports(data: FakeData, key: str, nets: list[float], newest: D = NEWEST) -> None:
    for back, net in enumerate(reversed(nets)):
        day = newest - timedelta(7 * back)
        for name, value in ((f"cot.{key}", net), (f"cot.{key}.open_interest", 500_000)):
            data.point(
                name, day, value, known_on=day + timedelta(3), period="week", unit="contracts"
            )


def files(
    data: FakeData, parts: list[float], who: str = "fii", newest: D = D(2026, 12, 23)
) -> None:
    """Saved files of 100,000 contracts of one group; `parts` is the percent that is long."""
    days = [d for d in weekdays(newest - timedelta(len(parts) * 2), len(parts) * 2) if d <= newest]
    for day, part in zip(days[-len(parts) :], parts, strict=True):
        data.point(f"in.{who}_future_index_long", day, part * 1000, period="day")
        data.point(f"in.{who}_future_index_short", day, (100 - part) * 1000, period="day")


@pytest.fixture
def world() -> FakeData:
    data = FakeData(today=TODAY)
    reports(data, "gold", [100_000 + 1000 * n for n in range(160)])
    prices(data, "GOLD", "GLOBAL")
    return data


def ask(db, founder, name, data, **given):
    run = run_capability(db, founder, f"positioning.{name}", given, data=data)
    assert run["result"]["payload"], run["reason"]
    return run["result"]


def refused(db, founder, name, data, **given):
    run = run_capability(db, founder, f"positioning.{name}", given, data=data)
    assert run["result"]["payload"] is None
    return run["result"]["reason_code"], run["reason"]


def fact(result, label):
    return next((f["value"] for f in result["payload"]["facts"] if f["label"] == label), None)


def table(result, title):
    return next(t["rows"] for t in result["payload"]["tables"] if t["title"] == title)


def notes(result):
    return " ".join(result["payload"]["notes"])


# Crowds


def test_a_crowded_market_by_hand(db, founder, world):
    """156 weeks from 104,000 to 259,000 net: the newest is the highest, so place 100."""
    reports(world, "crude", [0, 400, *[100] * 150, 40, 80, 60, 50])
    result = ask(db, founder, "crowded", world)
    gold, crude = table(result, "Markets, the most one-sided first")
    assert gold == ["Gold", "2026-12-15", 100, 100, 259_000, 1000, 51.8, "long"]
    assert crude[2] == 12.5, "50 between 0 and 400"
    assert crude[7] == "no" and crude[5] == -10
    assert result["payload"]["data"]["chosen"] == "gold"
    assert result["status"] == "partial" and "Silver is left out" in notes(result)
    assert "Crowded alone is no reason to trade" in notes(result)


def test_upstream_defect_ud_02_a_report_counts_only_once_it_is_public(db, founder, world):
    """On Thursday the 17th the position of Tuesday the 15th was not published yet. The original
    filters by the day of the position and would use it three days early."""
    for on, newest in ((D(2026, 12, 17), "2026-12-08"), (D(2026, 12, 18), "2026-12-15")):
        result = ask(db, founder, "crowded", world, market="gold", on=on)
        assert table(result, "Markets, the most one-sided first")[0][1] == newest
    wrong = original("cot-contrarian-detector", "cot_index").sort_dedupe_rows(
        [{"date": "2026-12-08"}, {"date": "2026-12-15"}])  # fmt: skip
    assert [r for r in wrong if r["date"] <= "2026-12-17"][-1]["date"] == "2026-12-15"


def test_old_short_and_flat_reports_are_refused(db, founder):
    data = FakeData(today=TODAY)
    reports(data, "gold", list(range(160)), newest=D(2026, 12, 10))
    reports(data, "silver", list(range(160)), newest=D(2026, 12, 8))
    reports(data, "copper", list(range(155)))
    reports(data, "crude", [7] * 160)
    assert ask(db, founder, "crowded", data, market="gold")
    assert "too old" in refused(db, founder, "crowded", data, market="silver")[1]
    assert "needs 156 weekly reports and has 155" in refused(
        db, founder, "crowded", data, market="copper")[1]  # fmt: skip
    assert "never changed" in refused(db, founder, "crowded", data, market="crude")[1]
    assert "still ahead" in refused(db, founder, "crowded", data, on=D(2027, 1, 1))[1]


def test_indian_index_futures_by_hand(db, founder):
    """From 10% to 58% long in steps of 0.4, then 14%: (14 - 10) / (57.6 - 10) = 8.4."""
    data = FakeData(today=TODAY)
    files(data, [*[10 + 0.4 * n for n in range(120)], 14])
    files(data, [50.0] * 60 + [60.0] * 61, "client")
    result = ask(db, founder, "india", data, sessions=121)
    assert fact(result, "Part that is long") == 14 and fact(result, "Place") == 8.4
    assert fact(result, "Net contracts") == 14_000 - 86_000
    assert "crowded short" in result["payload"]["headline"]
    rows = {r[0]: r for r in table(result, "The four groups")}
    assert rows["Clients of brokers (mostly private people)"][2] == 100
    assert "Brokers for themselves" in notes(result) and result["status"] == "partial"


def test_too_few_or_old_indian_files_are_refused_with_the_way_out(db, founder):
    data = FakeData(today=TODAY)
    assert "Get today's files now" in refused(db, founder, "india", data)[1]
    files(data, [10.0 + n for n in range(50)])
    code, why = refused(db, founder, "india", data)
    assert code == "too_short" and "60 trading days and has 50" in why
    data = FakeData(today=TODAY)
    files(data, [10.0 + n for n in range(70)])
    short = ask(db, founder, "india", data)
    assert "among the last 70 days" in short["payload"]["headline"]
    assert "Only 70 trading days are here and not 250" in notes(short)
    gate = ask(db, founder, "gate", data, market="nifty50")
    assert "among only 70 days" in str(gate["payload"])
    assert fact(ask(db, founder, "india", data, sessions=60), "Place") == 100
    late = FakeData(today=TODAY)
    files(late, [10.0 + n for n in range(70)], newest=D(2026, 12, 14))
    assert "too old" in refused(db, founder, "india", late, sessions=60)[1]


# News


def test_good_news_that_no_longer_helps_by_hand(db, founder, world):
    """First: 60 daily changes of +0.4% and -0.398% in turn spread by 0.4025%, so three days move
    0.6972% as a rule. From 2,000 to 1,960 is -2%: -2.87 usual moves."""
    result = ask(db, founder, "news_reaction", world, market="gold", news=NEWS)
    rows = table(result, "Your news and what followed")
    assert rows[0][3:6] == ["2026-11-24", -2, pytest.approx(-2.87, abs=0.01)]
    assert [r[6] for r in rows] == ["went against it"] * 3
    assert result["payload"]["data"]["state"] == "yes"
    assert fact(result, "News that paid the crowd") == 0
    assert "have no time" not in notes(result) and "as a rule" not in notes(result)


def test_what_does_not_count_is_said_for_each(db, founder, world):
    more = "\n2026-12-11; rise; Same days as before\n2026-12-08; fall; Bad for gold\n" \
        "2026-12-23; rise; Too new\n2026-10-01; rise; Too old"  # fmt: skip
    result = ask(db, founder, "news_reaction", world, market="gold", news=NEWS + more)
    said = {r[1]: r[6] for r in table(result, "Your news and what followed")}
    assert said["Same days as before"] == "counts with the one before"
    assert said["Bad for gold"] == "was no good news for this crowd"
    assert said["Too new"] == "has not had 3 trading days yet"
    assert said["Too old"] == "outside the time you chose"
    assert fact(result, "Separate news that count") == 3


def test_upstream_defect_ud_10_the_usual_window_holds_three_separate_news(db, founder, world):
    """The original looks back 10 days. From Wednesday the 23rd they hold 8 trading days, and three
    news with three days each need 9."""
    code, why = refused(db, founder, "news_reaction", world, market="gold", news=NEWS, window=10)
    assert code == "window_too_short" and "need 9" in why
    assert ask(db, founder, "news_reaction", world, market="gold", news=NEWS)["status"] == "ok"


@pytest.mark.parametrize("on", weekdays(D(2026, 12, 17), 5))
def test_the_usual_window_is_long_enough_on_every_weekday(db, founder, world, on):
    news = "\n".join(f"{on - timedelta(back)}; rise; News {back}" for back in (40, 25, 10))
    result = ask(db, founder, "news_reaction", world, market="gold", crowd="long", news=news, on=on)
    assert fact(result, "Separate news that count") == 3
    # The ten days of the original hold nine trading days only on a Thursday or a Friday.
    if on.weekday() < 3:
        code, _ = refused(db, founder, "news_reaction", world, market="gold", crowd="long",
                          news=news, on=on, window=10)  # fmt: skip
        assert code == "window_too_short"


def test_two_news_are_not_enough_and_nobody_is_guessed_to_be_crowded(db, founder, world):
    two = "\n".join(NEWS.splitlines()[:2])
    result = ask(db, founder, "news_reaction", world, market="gold", news=two)
    assert result["status"] == "partial" and "2 separate news count, 3" in (
        result["payload"]["headline"])  # fmt: skip
    data = FakeData(today=TODAY)
    prices(data, "RELIANCE", "IN")
    code, _ = refused(db, founder, "news_reaction", data, symbol="RELIANCE", news=NEWS)
    assert code == "no_crowd"
    share = ask(db, founder, "news_reaction", data, symbol="RELIANCE", crowd="long", news=NEWS)
    assert share["payload"]["data"]["state"] == "yes"
    short = ask(db, founder, "news_reaction", data, symbol="RELIANCE", crowd="short",
                news=NEWS.replace("rise", "fall"))  # fmt: skip
    assert short["payload"]["data"]["why"] == "paid_the_crowd"


@pytest.mark.parametrize(("time", "market", "counts"), [
    (None, "IN", D(2026, 12, 4)), ("15:29", "IN", D(2026, 12, 4)), ("15:30", "IN", D(2026, 12, 5)),
    # Half past midnight in India is two in the afternoon of the day before in New York.
    ("00:30", "US", D(2026, 12, 3)), ("02:30", "US", D(2026, 12, 4)),
    ("04:00", "CRYPTO", D(2026, 12, 3)), ("06:00", "CRYPTO", D(2026, 12, 4)),
])  # fmt: skip
def test_the_day_on_which_a_price_can_first_show_the_news(time, market, counts):
    assert (
        first_day(News(day=D(2026, 12, 4), good_for="rise", what="x", time=time), market) == counts
    )


# The weekly chart


def test_the_weekly_chart_names_the_signs_and_the_stop(db, founder, world):
    """The week of 7 December: a high of 2,100 and a close of 1,955 below the 1,964 before."""
    result = ask(db, founder, "week_turn", world, market="gold", crowd="long")
    rows = table(result, "The three signs")
    assert [r[1] for r in rows] == ["2026-12-07", "2026-12-07", "not seen"]
    assert fact(result, "Wrong beyond") == "2,100" and fact(result, "How sure") == "high"
    assert "turned down" in result["payload"]["headline"]
    up = ask(db, founder, "week_turn", world, market="gold", crowd="short")
    assert "has not turned against the crowd" in up["payload"]["headline"]


def test_a_yen_rate_is_turned_round(db, founder):
    """The future is dollars for a yen and the free rate is yen for a dollar: its low is a high."""
    data = FakeData(today=TODAY)
    prices(data, "USDJPY", "FX", scale=300_000, flip=True)
    result = ask(db, founder, "week_turn", data, market="yen", crowd="long")
    assert result["payload"]["data"]["state"] == "yes"
    assert result["payload"]["data"]["stop"] == pytest.approx(2100 / 300_000)
    assert fact(result, "Wrong beyond") == "0.007"


# The gate


def test_three_proofs_make_a_plan(db, founder, world):
    result = ask(db, founder, "gate", world, market="gold", news=NEWS)
    data = result["payload"]["data"]
    assert (data["verdict"], data["short"], data["stop"]) == ("ready", True, 2100)
    assert data["states"] == {"crowd": "yes", "news": "yes", "price": "yes"}
    assert data["sure"] == "medium", "three news are never better than medium"
    assert "would sell and be wrong above 2,100" in result["payload"]["headline"]
    assert "not measured how often" in notes(result)


def test_a_no_ends_it_and_nothing_later_is_looked_at(db, founder):
    """There are no prices at all here, and the gate does not even ask for them."""
    data = FakeData(today=TODAY)
    reports(data, "gold", [*[100] * 10, 0, 400, *[100] * 148])
    result = ask(db, founder, "gate", data, market="gold", news=NEWS)
    assert result["payload"]["data"]["verdict"] == "rejected"
    assert [r[1] for r in table(result, "The three proofs")] == [
        "no", "not needed any more", "not needed any more"]  # fmt: skip


def test_without_news_a_turned_chart_does_not_count_yet(db, founder, world):
    result = ask(db, founder, "gate", world, market="gold")
    assert result["payload"]["data"]["verdict"] == "crowded"
    assert result["payload"]["data"]["ready"] is False and "does not count yet" in notes(result)
    assert fact(result, "Wrong beyond") is None


def test_a_missing_proof_is_never_a_yes(db, founder):
    data = FakeData(today=TODAY)
    reports(data, "cotton", list(range(160)))
    result = ask(db, founder, "gate", data, market="cotton", news=NEWS)
    assert result["payload"]["data"]["verdict"] == "not_enough" and result["status"] == "partial"
    assert "no free price of Cotton" in result["payload"]["headline"]
    result = ask(db, founder, "gate", data, market="gold", news=NEWS)
    assert result["payload"]["data"]["verdict"] == "not_enough"


def test_the_price_of_a_fund_is_no_stop_for_a_contract(db, founder):
    data = FakeData(today=TODAY)
    reports(data, "wheat", list(range(160)))
    prices(data, "WEAT", "US")
    result = ask(db, founder, "gate", data, market="wheat", news=NEWS)
    assert result["payload"]["data"]["verdict"] == "ready"
    assert result["payload"]["data"]["stop"] is None and "no stop for a contract" in notes(result)


def test_a_price_that_the_person_chose_is_named_everywhere(db, founder, world):
    prices(world, "RELIANCE", "IN")
    result = ask(db, founder, "gate", world, market="gold", news=NEWS, symbol="RELIANCE")
    assert result["payload"]["data"]["stop"] is None
    assert "You chose another price" in notes(result)
    chart = ask(db, founder, "week_turn", world, market="gold", crowd="long", symbol="RELIANCE")
    assert chart["payload"]["headline"].startswith("Gold (by the price of RELIANCE)")


def test_the_nifty_goes_through_the_same_gate(db, founder):
    data = FakeData(today=TODAY)
    files(data, [10 + 0.1 * n for n in range(260)])
    prices(data, "NIFTY50", "IN", scale=12)
    result = ask(db, founder, "gate", data, market="nifty50", news=NEWS)
    assert result["payload"]["data"]["verdict"] == "ready"
    assert result["payload"]["data"]["stop"] == 25_200


# The size


def test_nifty_lots_by_hand(db, founder):
    """200 points x 65 units = 13,000 a lot. 1% of 20 lakh is 20,000: one lot."""
    result = ask(db, founder, "futures_size", FakeData(today=TODAY), contract="nifty50",
                 entry=24000, stop=23800, account=2_000_000)  # fmt: skip
    assert fact(result, "Contracts") == 1
    assert fact(result, "Loss of one contract at the stop") == 13_000
    charged = fact(result, "Charges if stopped out")
    assert 0 < charged < 2_000 and fact(result, "Loss at the stop") == 13_000 + charged
    assert "at most 1 lot of NIFTY50" in result["payload"]["headline"]
    assert fact(result, "Part of the account") == round((13_000 + charged) / 20_000, 2)
    assert "may not send money abroad" not in notes(result)
    none = ask(db, founder, "futures_size", FakeData(today=TODAY), contract="nifty50",
               entry=24000, stop=23800, account=1_000_000)  # fmt: skip
    assert fact(none, "Contracts") == 0 and "Not even one" in none["payload"]["headline"]


def test_the_loss_of_index_futures_holds_their_charges(db, founder):
    """The case of the review: two lots lose 9,880 by price and 11,686 with charges, and 10,000 may
    be lost. Both services for futures say the same."""
    given = {"entry": 24000, "stop": 23924, "account": 1_000_000, "risk_percent": 1}
    here = ask(db, founder, "futures_size", FakeData(today=TODAY), contract="nifty50", **given)
    own = ask(db, founder, "futures_size", FakeData(today=TODAY), contract="own", own_size=65,
              own_step=0.05, **given)  # fmt: skip
    there = run_capability(db, founder, "risk.futures_size", {"lot_size": 65, **given},
                           data=FakeData(today=TODAY))["result"]  # fmt: skip
    assert "Those of goods are different" in notes(own)
    for one in (here, there, own):
        assert fact(one, "Contracts") == 1 and fact(one, "Loss at the stop") <= 10_000
    assert fact(here, "Loss at the stop") == fact(there, "Loss at the stop")


def test_a_world_contract_from_a_rupee_account(db, founder):
    """Gold: 10 points x 100 ounces x 90 rupees = 90,000. 1% of 2 crore is 2 lakh: two."""
    result = ask(db, founder, "futures_size", FakeData(today=TODAY), contract="gold", short=True,
                 entry=2300, stop=2310, account=20_000_000, usdinr=90)  # fmt: skip
    assert fact(result, "Contracts") == 2 and fact(result, "Loss at the stop") == 180_000
    assert "may not send money abroad" in notes(result) and "MCX" in notes(result)
    capped = ask(db, founder, "futures_size", FakeData(today=TODAY), contract="gold", short=True,
                 entry=2300, stop=2310, account=20_000_000, usdinr=90,
                 margin=15_000_000)  # fmt: skip
    assert fact(capped, "Contracts") == 1, "only one margin fits the account"


def test_a_bond_price_in_32nds_is_not_taken_for_a_decimal(db, founder):
    given = {"contract": "ust30y", "stop": 108, "account": 100_000, "account_money": "USD"}
    code, why = refused(db, founder, "futures_size", FakeData(), entry=110.16, **given)
    assert code == "off_step" and "110'16" in why
    assert fact(ask(db, founder, "futures_size", FakeData(), entry=110.5, risk_percent=3, **given),
                "Contracts") == 1  # fmt: skip


def test_impossible_sizes_are_refused(db, founder):
    data = FakeData(today=TODAY)
    given = {"contract": "nifty50", "account": 1_000_000}
    assert "below" in refused(db, founder, "futures_size", data, entry=100, stop=101, **given)[1]
    assert (
        "one step" in refused(db, founder, "futures_size", data, entry=100, stop=99.99, **given)[1]
    )
    assert "price at which" in refused(db, founder, "futures_size", data, contract="pound", stop=1,
                                       account=1)[1]  # fmt: skip
    assert "enter its size" in refused(db, founder, "futures_size", data, contract="own", entry=9,
                                       stop=8, account=1)[1]  # fmt: skip
    assert "is known" in refused(db, founder, "futures_size", data, entry=9, stop=8, own_size=3,
                                 **given)[1]  # fmt: skip


def test_contracts_are_those_of_the_original(db, founder):
    old, rng, counts = original("futures-position-sizer", "futures_sizing"), random.Random(5), set()
    codes = {"sp500": "ES", "yen": "J6", "natgas": "NG", "ust10y": "ZN", "bitcoin": "BT",
             "euro": "E6", "copper": "HG", "ust2y": "ZT"}  # fmt: skip
    start = {"sp500": 5000, "yen": 0.0065, "natgas": 3, "ust10y": 110, "bitcoin": 60000,
             "euro": 1.08, "copper": 4, "ust2y": 102}  # fmt: skip
    for name, code in codes.items():
        spec = old.CONTRACT_SPECS[code]
        held = markets.CONTRACTS[name]
        assert (float(held.size), float(held.tick)) == (spec["multiplier"], spec["tick_size"])
        for _ in range(4):
            entry = round(start[name] / spec["tick_size"]) * held.tick
            stop = entry + held.tick * rng.choice([-1, 1]) * rng.randint(5, 80)
            short, account = stop > entry, rng.randint(20_000, 900_000)
            was = old.size_futures_position(
                symbol=code, direction="SHORT" if short else "LONG", entry=float(entry),
                stop=float(stop), stop_source="operator", spec=spec, account_size=account,
                risk_pct=1.5, max_contracts=None, fx_rate=1.0, as_of="2026-12-24",
            )  # fmt: skip
            result = ask(db, founder, "futures_size", FakeData(today=TODAY), contract=name,
                         short=short, entry=str(entry), stop=str(stop), account=account,
                         account_money="USD", risk_percent=1.5)  # fmt: skip
            counts.add(was["contracts"])
            assert fact(result, "Contracts") == was["contracts"], (name, entry, stop, account)
    assert len(counts) > 5


def test_every_world_contract_is_that_of_the_original():
    old = original("futures-position-sizer", "futures_sizing").CONTRACT_SPECS
    theirs = sorted((s["multiplier"], s["tick_size"], s["source_url"]) for s in old.values())
    ours = sorted((float(c.size), float(c.tick), c.source) for c in markets.CONTRACTS.values())
    assert ours == theirs and len(ours) == 23
    assert sum(c.bond for c in markets.CONTRACTS.values()) == 4


# The weekly flow


def go(db, user, given: dict, data) -> dict:
    run_id = engine.start(db, user, ready()["against-the-crowd-weekly"], given)
    return again(db, user, run_id, data)


def again(db, user, run_id, data) -> dict:
    models = {"groq": Fake("no"), "claude": Fake("no")}
    advance(db, user.tenant_id, run_id, models, lambda run: engine.carry(run, data))
    return runs.read(db, user, run_id)


def test_the_flow_ends_without_an_idea_unless_all_is_proved(db, founder, world):
    assert ready()["against-the-crowd-weekly"].check() == []
    run = go(db, founder, {"account": 100_000, "account_money": "USD"}, world)
    assert run["status"] == "done", run["reason"]
    parts = {p["step"]: p for p in run["result"]["payload"]["parts"]}
    assert parts["gate"]["data"]["market"] == "gold", "the most crowded one"
    assert "size" not in parts and "keep" not in parts


def test_a_proved_trade_waits_for_a_yes_and_is_then_kept(db, web, founder, world):
    """At 1,955 with the stop at 2,100, one gold contract loses 14,500 dollars."""
    given = {"market": "gold", "news": NEWS, "account": 2_000_000, "account_money": "USD"}
    run = go(db, founder, given, world)
    assert run["status"] == "paused", run["reason"]
    with db.space(founder.tenant_id) as conn:
        (waiting,) = approvals.waiting(conn)
        assert not conn.execute("SELECT 1 FROM theses").fetchall()
    assert "GOLD-FUT" in waiting["says"]
    assert approvals.decide(web, founder, waiting["id"], True)
    done = again(db, founder, run["id"], world)
    parts = {p["step"]: p for p in done["result"]["payload"]["parts"]}
    assert (
        parts["size"]["data"]["contracts"] == 1 and float(parts["size"]["data"]["loss"]) == 14_500
    )
    kept = parts["keep"]["data"]
    assert (kept["symbol"], kept["short"]) == ("GOLD-FUT", True)
    assert float(kept["stop"]) == 2100 and float(kept["point_value"]) == 100


def test_an_empty_risk_box_takes_the_saved_percent_as_the_other_size_does(db, founder):
    """2% saved, 1 crore: 2,00,000 may be lost and a lot loses 1,000 x 65, so 3 lots in both."""
    from uuid import uuid4

    from finbuzz.services.risk import limits

    given = {"entry": 24000, "stop": 23000, "account": 10_000_000}
    with db.space(founder.tenant_id) as conn:
        held = limits.RiskLimits(account=10_000_000, risk_per_trade=2, most_position=100)
        limits._put(conn, str(uuid4()), held)
    data = FakeData(today=TODAY)
    here = ask(db, founder, "futures_size", data, contract="nifty50", **given)
    there = run_capability(db, founder, "risk.futures_size", {"lot_size": 65, **given}, data=data)
    assert fact(here, "Contracts") == fact(there["result"], "Contracts") == 3
    assert "your saved 2% for one trade counts" in notes(here)
