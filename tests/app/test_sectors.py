"""Sectors, themes, flows and owners, from the form to the saved answer."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from finbuzz.core.db import Database
from finbuzz.core.identity import User
from finbuzz.finance import sectors
from finbuzz.services.market.common import say_day

from .fake_data import FakeData, weekdays
from .market_data import START, index_prices, small_market
from .market_data import run_on_last_day as run_capability
from .test_market_breadth import answer
from .test_pages_work import user_of

DAYS = 420
MORE = {"NIFTYAUTO": 0.12, "NIFTYMETAL": -0.1}


def seven_sectors() -> FakeData:
    trends = {"NIFTYBANK": 0.2, "NIFTYIT": 0.1, "NIFTYFMCG": -0.05, "NIFTYPHARMA": -0.02}
    fake = small_market(DAYS, trends=trends)
    for n, (name, trend) in enumerate(MORE.items()):
        shares = [f"{name[5:]}{k}" for k in range(6)]
        for k, share in enumerate(shares):
            fake.share(share, start=START, days=DAYS, trend=trend, wiggle=0.6, seed=90 + 10 * n + k)
        fake.index("NIFTY50", shares, since=START)
        fake.index(name, shares, since=START)
        index_prices(fake, name, DAYS, 70 + n, trend, wild=0.2)
    for n, name in enumerate(("NIFTYBANK", "NIFTYIT", "NIFTYFMCG", "NIFTYPHARMA", "NIFTYENERGY")):
        index_prices(fake, name, DAYS, 80 + n, trends.get(name, 0.05), wild=0.2)
    return fake


REST_OF_ELEVEN = ("NIFTYPSUBANK", "NIFTYREALTY", "NIFTYMEDIA", "NIFTYINFRA")
ELEVEN = ("NIFTYIT", "NIFTYAUTO", "NIFTYBANK", "NIFTYPSUBANK", "NIFTYREALTY", "NIFTYMEDIA",
          "NIFTYINFRA", "NIFTYFMCG", "NIFTYPHARMA", "NIFTYENERGY", "NIFTYMETAL")  # fmt: skip


def eleven_sectors(fake: FakeData | None = None, trend: float | None = None) -> FakeData:
    """Every Nifty sector index with its members. `trend`: the same for every share."""
    fake = fake or seven_sectors()
    for n, name in enumerate(ELEVEN):
        if name in fake._members and trend is None:
            continue
        shares = [f"{name[5:]}{k}" for k in range(6)]
        for k, share in enumerate(shares):
            fake.share(share, start=START, days=DAYS, seed=300 + 10 * n + k, wiggle=0.6,
                       trend=trend if trend is not None else 0.1 * (n % 3 - 1))  # fmt: skip
        fake._members[name] = []
        fake.index(name, shares, since=START)
    return fake


def band(r: float) -> float:
    """The original's bands for the part of the shares in an uptrend."""
    if r >= 0.50:
        return min(100, 90 + (r - 0.50) / 0.10 * 10)
    if r >= 0.37:
        return 70 + (r - 0.37) / 0.13 * 19
    if r >= 0.25:
        return 40 + (r - 0.25) / 0.12 * 29
    if r >= 0.097:
        return 10 + (r - 0.097) / 0.153 * 29
    return max(0, r / 0.097 * 9)


def health_by_hand(fake: FakeData) -> int:
    each = []
    for name in ELEVEN:
        members = [s for s, *_ in fake._members[name]]
        closes = {s: [r.close for r in fake._rows["IN", s]] for s in members}
        shares = []
        for back in range(10, -1, -1):
            up = 0
            for whole in closes.values():
                c = whole[: len(whole) - back]
                mean = {n: sum(c[-n:]) / n for n in (20, 50, 200)}
                up += bool(c[-1] > mean[20] and c[-1] > mean[200] and mean[50] > mean[200]
                           and c[-1] >= 1.3 * min(c[-252:]) and c[-1] > c[-21])  # fmt: skip
            shares.append(up / len(closes))
        slope = sum(shares[-10:]) / 10 - sum(shares[:-1]) / 10
        push = 5 if slope > 1e-9 else -5 if slope < -1e-9 else 0
        each.append(min(100, max(0, band(shares[-1]) + push)))
    return round(sum(each) / 11)


def test_the_health_of_the_sectors_is_the_originals_over_all_eleven(db, founder) -> None:
    fake = eleven_sectors()
    found = answer(run_capability(db, founder, "sectors.rotation", {"index": "NIFTY50"}, data=fake))
    assert found["data"]["health"] == health_by_hand(fake)
    assert 0 < found["data"]["health"] < 100 and found["data"]["without"] == ""
    fact = next(f for f in found["facts"] if f["label"] == "Health of the sectors")
    assert fact["value"] == found["data"]["health"]


def test_with_no_share_in_an_uptrend_the_health_is_zero(db, founder) -> None:
    fake = eleven_sectors(trend=-0.3)
    found = answer(run_capability(db, founder, "sectors.rotation", {"index": "NIFTY50"}, data=fake))
    assert found["data"]["health"] == 0


def test_with_fewer_than_eleven_sectors_there_is_no_health(db, founder) -> None:
    found = answer(run_capability(db, founder, "sectors.rotation", {"index": "NIFTY50"},
                                  data=seven_sectors()))  # fmt: skip
    assert found["data"]["health"] is None
    for name in ("Nifty PSU Bank", "Nifty Realty", "Nifty Media", "Nifty Infrastructure"):
        assert name in found["data"]["without"]


def test_sectors_in_order_of_three_months(db: Database, founder: User) -> None:
    fake = seven_sectors()
    found = answer(run_capability(db, founder, "sectors.rotation", {"index": "NIFTY50"}, data=fake))
    data = found["data"]
    for name in data["order"]:
        rows = fake.bars(name, START).rows
        assert data["moves"][name]["quarter"] == pytest.approx(
            (rows[-1].close / rows[-64].close - 1) * 100)  # fmt: skip
    quarter = [data["moves"][n]["quarter"] for n in data["order"]]
    assert quarter == sorted(quarter, reverse=True)
    assert data["phase"] in sectors.INDIA_PHASES
    assert "not calibrated for India" in " ".join(found["notes"])


def test_without_members_the_order_stays_and_the_gap_is_said(db: Database, founder: User) -> None:
    given = {"index": "NOSUCH"}
    run = run_capability(db, founder, "sectors.rotation", given, data=seven_sectors())
    found = answer(run)
    assert run["result"]["status"] == "partial"
    assert found["data"]["phase"] is None and len(found["data"]["order"]) == 7
    assert "NOSUCH" in " ".join(found["notes"])


def theme(trend: float, count: int = 5) -> tuple[FakeData, list[str]]:
    fake = FakeData(today=weekdays(START, DAYS)[-1])
    names = [f"TH{n}" for n in range(count)]
    index_prices(fake, "NIFTY50", DAYS, 1)
    for n, name in enumerate(names):
        fake.share(name, start=START, days=DAYS, trend=trend, wiggle=0.8, seed=n + 1)
    return fake, names


def mine(shares: list[str]) -> dict:
    return {"name": "Mine", "shares": shares, "only_mine": True}


def test_a_rising_theme_is_hotter_than_a_flat_one(db: Database, founder: User) -> None:
    fast, names = theme(0.35)
    flat, _ = theme(0.01)
    hot = answer(run_capability(db, founder, "sectors.themes", mine(names), data=fast))
    cool = answer(run_capability(db, founder, "sectors.themes", mine(names), data=flat))
    assert hot["data"]["themes"]["Mine"]["heat"] > cool["data"]["themes"]["Mine"]["heat"] + 20
    assert hot["data"]["themes"]["Mine"]["move"] > 0
    assert hot["data"]["score"] > 50


def test_a_bonus_does_not_cool_a_theme(db: Database, founder: User) -> None:
    fake, names = theme(0.35)
    plain = answer(run_capability(db, founder, "sectors.themes", mine(names), data=fake))
    for name in names[:3]:
        fake.bonus(name, fake.today - timedelta(20), 2)
    after = answer(run_capability(db, founder, "sectors.themes", mine(names), data=fake))
    assert after["data"] == plain["data"]


def test_a_theme_with_too_few_prices_is_not_read(db: Database, founder: User) -> None:
    fake, names = theme(0.35, 4)
    run = run_capability(db, founder, "sectors.themes", mine([*names, "NONE1", "NONE2"]), data=fake)
    assert run["result"]["reason_code"] == "too_few_members"


def test_the_first_line_says_how_many_themes_could_not_be_read(db: Database, founder: User) -> None:
    fake, names = theme(0.35)
    given = {"name": "Mine", "shares": names}
    found = answer(run_capability(db, founder, "sectors.themes", given, data=fake))
    assert "themes could not be read" in found["headline"]


def test_a_heat_without_one_of_its_parts_says_so_in_the_first_line(db, founder) -> None:
    fake = FakeData(today=weekdays(START, DAYS)[-1])
    names = [f"TH{n}" for n in range(5)]
    index_prices(fake, "NIFTY50", DAYS, 1)
    for n, name in enumerate(names):  # listed too recently for the uptrend part
        fake.share(name, start=weekdays(START, DAYS)[-150], days=150, trend=0.3, wiggle=0.8,
                   seed=n + 1)  # fmt: skip
    run = run_capability(db, founder, "sectors.themes", mine(names), data=fake)
    found = answer(run)
    assert "from 3 of 4 parts" in found["headline"]
    assert run["result"]["status"] == "partial" and run["result"]["reason_code"] == "part_missing"


def money(days: int = 40, late: int = 0) -> FakeData:
    fake = FakeData(today=weekdays(START, 100)[-1])
    index_prices(fake, "NIFTY50", 100, 1)
    for n, on in enumerate(weekdays(START, 100 - late)[-days:]):
        fake.point("in.fii_cash_net", on, -100.0 if n % 4 else 20.0, period="day", unit="INR crore")
        fake.point("in.dii_cash_net", on, 150.0, period="day", unit="INR crore")
    return fake


def test_flows_add_up(db: Database, founder: User) -> None:
    found = answer(run_capability(db, founder, "sectors.flows", {}, data=money()))
    net = [-100.0 if n % 4 else 20.0 for n in range(40)]
    assert found["data"]["flows"]["fii"]["month"] == sum(net[-21:])
    assert found["data"]["flows"]["dii"]["streak"] == 40
    both = [a + 150 for a in net][-21:]
    assert found["data"]["score"] == sectors.lean_score(sum(both) / sum(map(abs, both)))


def uneven() -> tuple[FakeData, list[date]]:
    """Foreign funds saved three trading days less than Indian institutions."""
    fake = money()
    days = weekdays(START, 100)
    fake._points["in.fii_cash_net"] = fake._points["in.fii_cash_net"][:-3]
    return fake, days


def test_each_fund_figure_is_shown_with_its_own_day(db: Database, founder: User) -> None:
    fake, days = uneven()
    found = answer(run_capability(db, founder, "sectors.flows", {}, data=fake))
    first, second = found["headline"].split("; ")
    assert first.startswith("Foreign funds") and first.endswith(f"on {say_day(days[-4])}")
    assert second.startswith("Indian institutions") and f"on {say_day(days[-1])}" in second
    (rows,) = [t for t in found["tables"] if t["title"] == "Net amounts in shares"]
    assert [r[1] for r in rows["rows"]] == [str(days[-4]), str(days[-1])]
    values = {f["label"]: f["value"] for f in found["facts"]}
    assert values["Foreign funds, that day"] == str(days[-4])
    # The newer group's later days are drawn too.
    assert found["charts"][0]["x"][-1] == str(days[-1])
    assert found["data"]["days"] == {"fii": str(days[-4]), "dii": str(days[-1])}


def test_old_flows_say_their_age(db: Database, founder: User) -> None:
    run = run_capability(db, founder, "sectors.flows", {}, data=money(late=10))
    assert run["result"]["status"] == "stale"
    run = run_capability(db, founder, "sectors.flows", {}, data=money(days=5))
    assert answer(run)["data"]["score"] is None


def test_the_page_of_a_result_says_that_it_is_old(asha, owner, db: Database) -> None:
    fake = money(late=10)
    day = str(fake.today)
    run = run_capability(db, user_of(owner, "asha@example.com"), "sectors.flows", {"on": day},
                         data=fake)  # fmt: skip
    assert "<strong>Old data.</strong>" in asha.get(f"/runs/{run['id']}").text


def _owners(fake) -> dict:
    end = fake.today - timedelta(30)
    return {"symbol": "ABC", "quarters": [
        {"period_end": str(end - timedelta(91)), "published": str(end - timedelta(70)),
         "promoter": 50.0},
        {"period_end": str(end), "published": str(end + timedelta(9)), "promoter": 48.5},
    ]}  # fmt: skip


def test_owners_typed_once_are_used_on_every_page(db: Database, founder: User) -> None:
    fake, name = money(), "sectors.ownership"
    typed, alone = _owners(fake), {"symbol": "ABC"}
    before = run_capability(db, founder, name, alone, data=fake)
    assert before["result"]["status"] == "missing"
    assert "What to do: open nseindia.com" in before["reason"] and "choose ABC" in before["reason"]
    run_capability(db, founder, name, typed, data=fake, question="Example: Who owns it")
    nothing = run_capability(db, founder, name, alone, data=fake)
    assert nothing["result"]["payload"] is None, "the figures of an example are nobody's"
    run_capability(db, founder, name, typed, data=fake)
    again = answer(run_capability(db, founder, name, alone, data=fake))
    assert again["data"]["changes"] == {"promoter": -1.5}
    assert again["notes"][0].startswith("You typed these figures on ")
    other = run_capability(db, founder, name, {"symbol": "XYZ"}, data=fake)
    assert other["result"]["payload"] is None
    then = {**alone, "on": str(fake.today - timedelta(60))}
    early = answer(run_capability(db, founder, name, then, data=fake))
    assert early["data"]["changes"] == {}, "the last quarter was not filed on that day"


def test_nobody_gets_the_owners_that_another_person_typed(asha, ravi, owner, db) -> None:
    fake, name = money(), "sectors.ownership"
    run_capability(db, user_of(owner, "asha@example.com"), name, _owners(fake), data=fake)
    theirs = run_capability(db, user_of(owner, "ravi@example.com"), name, {"symbol": "ABC"},
                            data=fake)  # fmt: skip
    assert theirs["result"]["payload"] is None


def test_a_list_of_owners_counts_from_the_day_it_was_filed(db: Database, founder: User) -> None:
    fake = money()
    end = fake.today - timedelta(30)
    rows = [{"period_end": str(end - timedelta(91)), "published": str(end - timedelta(70)),
             "promoter": 50.0, "pledged": 1.0},
            {"period_end": str(end), "published": str(fake.today), "promoter": 48.5,
             "pledged": 9.0}]  # fmt: skip
    given = {"symbol": "ABC", "quarters": rows}
    found = answer(run_capability(db, founder, "sectors.ownership", given, data=fake))
    assert found["data"]["changes"] == {"promoter": -1.5, "pledged": 8.0}
    assert "lenders" in " ".join(found["notes"])
    before = {**given, "on": str(fake.today - timedelta(3))}
    earlier = answer(run_capability(db, founder, "sectors.ownership", before, data=fake))
    assert earlier["data"]["changes"] == {}
    assert date.fromisoformat(earlier["data"]["quarter"]) == end - timedelta(91)
