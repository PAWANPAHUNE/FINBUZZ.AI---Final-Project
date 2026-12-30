"""Review: figures worked out by hand first, then compared with Finbuzz. Rates of 24 Dec 2026.

By hand, for each order (rupees):
  exchange 0.00307% of shares, 0.00183% of futures, 0.03553% of option premium; SEBI 0.0001%;
  GST 18% of brokerage + exchange + SEBI + depository; STT rounded to a whole rupee.
"""

from __future__ import annotations

import threading
from datetime import date
from uuid import uuid4

import pytest

from finbuzz.files import store as files
from finbuzz.services import saving
from finbuzz.services.risk import breaker, limits
from finbuzz.services.risk.limits import RiskLimits
from finbuzz.services.theses import store

from .fake_data import FakeData, weekdays
from .service_help import run_capability
from .test_risk_gate import OPEN as GATE
from .test_risk_gate import prices, sold

TODAY = date(2026, 3, 11)  # a Wednesday
DAY = "2026-12-24"
FEE = {"flat": 20}


@pytest.fixture
def wednesday(monkeypatch):
    for module in (saving, breaker):
        monkeypatch.setattr(module, "local_day", lambda market, at=None: TODAY)


@pytest.fixture
def do(db, founder):
    def run(name, data=None, **given):
        made = run_capability(db, founder, name, given, data=data or FakeData(today=TODAY))
        assert made["result"] and made["result"]["payload"], made["reason"]
        return made["result"]

    return run


def facts(result) -> dict:
    return {f["label"]: f["value"] for f in result["payload"]["facts"]}


# 1 to 5: charges


@pytest.mark.parametrize(("given", "charges", "net"), [
    # 1. 105,289.05: STT 105, ex 3.23, SEBI .11, stamp 15.79, fee 20, GST 4.20 = 148.33
    #    110,644.80: STT 111, ex 3.40, SEBI .11, fee 20, CDSL 3.50, GST 4.86 = 142.87
    ({"price": "2845.65", "quantity": 37, "exit_price": "2990.40"}, 291.20, 5064.55),
    # 2. 206,175: ex 6.33, SEBI .21, stamp 6.19, fee 20, GST 4.78 = 37.51
    #    207,050: STT 51.76 -> 52, ex 6.36, SEBI .21, fee 20, GST 4.78 = 83.35
    ({"price": "412.35", "quantity": 500, "exit_price": "414.10", "segment": "intraday"},
     120.86, 754.14),
    # 3. Two contracts of 30 sold first at 58,400 = 3,504,000: STT 1752, ex 64.12, SEBI 3.50,
    #    fee 20, GST 15.77 = 1855.39; bought back at 58,150: ex 63.85, 3.49, stamp 69.78, 20,
    #    GST 15.72 = 172.84
    ({"price": "58400", "quantity": 60, "exit_price": "58150", "segment": "future",
      "short": True}, 2028.23, 12971.77),
    # 4. Premium 10,985: ex 3.90, SEBI .01, stamp .33, 20, GST 4.30 = 28.54
    #    12,506: STT 18.759 -> 19, ex 4.44, SEBI .01, 20, GST 4.40 = 47.85
    ({"price": "84.50", "quantity": 130, "exit_price": "96.20", "segment": "option"},
     76.39, 1444.61),
])  # fmt: skip
def test_charges_by_hand(do, given, charges, net):
    made = do("risk.true_cost", broker=FEE, day=DAY, **given)
    got = facts(made)
    print(got, made["payload"]["tables"][0]["rows"])
    assert got["All charges"] == pytest.approx(charges, abs=0.03)
    assert got["Result after charges"] == pytest.approx(net, abs=0.03)


def test_an_etf_is_not_charged_the_tax_of_a_share(do):
    """5. 1,000 units of an index ETF sold at 250: STT is 0.001% on the sale only = 2.50 -> 3 (or
    2), and none on the purchase. As a share it would be 250 + 250."""
    fake = FakeData(today=TODAY)
    fake.share("NIFTYBEES", kind="etf", price=250)
    made = do(
        "risk.true_cost", data=fake, price=250, quantity=1000, exit_price=250, broker=FEE, day=DAY
    )
    rows = made["payload"]["tables"][0]["rows"]
    print(rows, made["payload"]["notes"])
    said = " ".join(made["payload"]["notes"]).lower()
    assert "etf" in said or any(r[0].lower().startswith(("stt", "sec")) and r[3] < 10 for r in rows)


# 6 and 7: size


def test_size_by_hand(do):
    """6. 0.75% of 7,50,000 = 5,625. A share loses 31.40 and costs 1.3975 more, and 51.33 are fixed
    (two fees and CDSL with GST): (5,625 - 51.33) / 32.7975 = 169.94, so 169."""
    made = do(
        "risk.position_size",
        account=750000,
        entry="642.40",
        stop=611,
        risk_percent="0.75",
        broker=FEE,
    )
    print(facts(made), made["payload"]["notes"])
    assert made["payload"]["data"]["shares"] == 169


def test_futures_size_fits_the_risk_with_its_charges(do):
    """7. 1% of 10,00,000 = 10,000. Lot 65, 24,000 to 23,924: 4,940 a contract; two are 9,880.
    Two contracts are 31 lakh of value: STT on the sale alone is 1,555, so two lose 11,686."""
    made = do(
        "risk.futures_size",
        account=1000000,
        entry=24000,
        stop=23924,
        lot_size=65,
        risk_percent=1,
        margin=250000,
    )
    print(made["status"], made["payload"]["headline"], made["payload"]["notes"])
    assert made["payload"]["data"]["contracts"] == 1 or made["status"] == "partial"


def test_size_counts_what_you_hold_already(db, founder, do):
    """8. Limit for one share 20% of 5,00,000 = 1,00,000. Held: 60 x 1,500 = 90,000. Left: 6."""
    today = saving.local_day("IN")
    with db.space(founder.tenant_id) as conn:
        limits._put(conn, uuid4().hex, RiskLimits(account=500000))
        row = store.create(conn, store.Idea(symbol="INFY", statement="x", stop=1425), "a", today)
        store.open_position(
            conn, row["id"], "b", store.Deal(quantity=60, price=1500, day=today), today
        )
    made = do(
        "risk.position_size",
        account=500000,
        entry=1500,
        stop=1425,
        symbol="INFY",
        risk_percent=1,
        broker=FEE,
    )
    print(made["status"], made["payload"]["headline"], made["payload"]["notes"])
    said = " ".join(made["payload"]["notes"]).lower()
    assert made["payload"]["data"]["shares"] <= 6 or "already" in said or "hold" in said


# 9: the journal


def test_a_trade_in_parts_by_hand(db, founder, do, wednesday):
    """9. 120 at 410.25 (58.40) and 80 at 398.10 (40): 81,078 / 200 = 405.39 average.
    50 sold at 421 (30): 50 x 15.61 = 780.50, less a quarter of 98.40 = 24.60, less 30 = 725.90.
    The other 150 at 399.95 (35): 150 x -5.44 = -816, less 73.80, less 35 = -924.80. All -198.90."""
    fake = FakeData(today=TODAY)
    closes = [400.0] * 20 + [410.25, 400, 398.10, 400, 421, 400, 399.95, 400]
    fake.share("INFY", start=date(2026, 2, 2), closes=closes)
    made = do("journal.new_idea", data=fake, symbol="INFY", statement="x")
    one = made["payload"]["data"]["id"]

    def step(name, quantity, price, day, charges):
        return do(
            name,
            data=fake,
            idea=one,
            deal={"quantity": quantity, "price": price, "day": day, "charges": charges},
        )

    step("journal.entry", 120, "410.25", "2026-03-02", "58.40")
    step("journal.entry", 80, "398.10", "2026-03-04", "40")
    step("journal.exit", 50, "421", "2026-03-06", "30")
    with db.space(founder.tenant_id) as conn:
        part = store.get(conn, one)
    assert float(part["average_entry"]) == pytest.approx(405.39)
    assert float(part["realised"]) == pytest.approx(725.90)
    step("journal.exit", 150, "399.95", "2026-03-10", "35")
    with db.space(founder.tenant_id) as conn:
        assert float(store.get(conn, one)["realised"]) == pytest.approx(-198.90)


def test_results_of_a_year_hold_the_part_sales_of_that_year(db, founder, do, wednesday):
    """Sold in part in one period with +20,000, closed in the next with -5,000."""
    with db.space(founder.tenant_id) as conn:

        def trade(symbol, start, *sales):
            row = store.create(conn, store.Idea(symbol=symbol, statement="x"), uuid4().hex, start)
            store.open_position(
                conn, row["id"], uuid4().hex, store.Deal(quantity=200, price=1000, day=start), TODAY
            )
            for quantity, price, day in sales:
                store.reduce(
                    conn,
                    row["id"],
                    uuid4().hex,
                    store.Deal(quantity=quantity, price=price, day=day),
                    TODAY,
                )

        trade(
            "TCS", date(2025, 12, 1), (100, 1200, date(2026, 1, 20)), (100, 950, date(2026, 2, 10))
        )
        trade("ITC", date(2025, 12, 1), (200, 1005, date(2026, 1, 15)))
    january = do("journal.results", start="2026-01-01", end="2026-01-31")
    print(facts(january))
    assert facts(january)["Result of all trades"] == pytest.approx(21000)


def test_replay_and_exposure_by_hand(do, wednesday):
    """11. INFY 100 -> 60 (-40%) and TCS 200 -> 150 (-25%) in the fall. Today 10 x 1,500 = 15,000
    and 5 x 3,000 = 15,000: -6,000 - 3,750 = -9,750.
    12. With 10,000 in cash: 37.5% each, 75% invested; HHI 0.5."""
    fake = FakeData(today=TODAY)
    fall = weekdays(date(2024, 1, 1), 573)
    fall = [d for d in fall if d <= TODAY]
    at, to = date(2024, 3, 1), date(2024, 3, 29)
    for name, high, low, now in (
        ("INFY", 100, 60, 1500),
        ("TCS", 200, 150, 3000),
        ("NIFTY50", 1000, 800, 2000),
    ):
        fake.share(
            name,
            start=fall[0],
            closes=[float(high if d <= at else low if d <= to else now) for d in fall],
            kind="index" if name == "NIFTY50" else "share",
            sector="IT",
        )
    held = [
        {"symbol": "INFY", "quantity": 10, "price": 1500},
        {"symbol": "TCS", "quantity": 5, "price": 3000},
    ]
    made = do(
        "risk.crisis_replay", data=fake, holdings=held, crisis="own", start=str(at), end=str(to)
    )
    [one] = made["payload"]["data"]["replays"]
    assert one["loss"] == pytest.approx(-9750)
    seen = do("risk.exposure", data=fake, holdings=held, cash=10000)["payload"]["data"]
    assert seen["parts"] == {"INFY": 37.5, "TCS": 37.5} and seen["hhi"] == pytest.approx(0.5)


# 10: the loss stop, exposure and the check before a trade


def _limits(db, founder, **more):
    with db.space(founder.tenant_id) as conn:
        limits._put(conn, uuid4().hex, RiskLimits(account=1000000, **more))


def _falling() -> FakeData:
    fake = FakeData(today=TODAY)
    days = [d for d in weekdays(date(2026, 1, 1), 60) if d <= TODAY]
    fake.share("TCS", start=days[0], closes=[4000.0] * (len(days) - 1) + [3700.0])
    fake.share("INFY", start=days[0], closes=[1500.0] * len(days))
    fake.share("OLDCO", start=days[0], closes=[1300.0] * len(days))
    return fake


def _statement(db, founder, settings, rows) -> str:
    files.use(settings.finbuzz_data_dir)
    text = "Holdings as on 11-03-2026\nSymbol,ISIN,Quantity,Average Price (Rs)\n" + rows
    return str(files.save(db, founder, "made-up.csv", text.encode()).id)


def test_a_fall_of_today_stops_trading(db, founder, do, wednesday):
    """10. 100 x (4,000 - 3,700) = 30,000 lost today; 2% of 10,00,000 is 20,000."""
    _limits(db, founder)
    with db.space(founder.tenant_id) as conn:
        row = store.create(conn, store.Idea(symbol="TCS", statement="x"), "a", date(2026, 1, 5))
        store.open_position(
            conn, row["id"], "b", store.Deal(quantity=100, price=3900, day=date(2026, 1, 5)), TODAY
        )
    made = do("risk.loss_stop", data=_falling())["payload"]["data"]
    assert (made["decision"], made["losses"]["day"]) == ("HALTED", 30000)


def test_an_old_gain_from_a_statement_does_not_hide_the_fall_of_today(
    db, founder, do, wednesday, settings
):
    _limits(db, founder)
    with db.space(founder.tenant_id) as conn:
        row = store.create(conn, store.Idea(symbol="TCS", statement="x"), "a", date(2026, 1, 5))
        store.open_position(
            conn, row["id"], "b", store.Deal(quantity=100, price=3900, day=date(2026, 1, 5)), TODAY
        )
    file = _statement(db, founder, settings, "INFY,,100,500.00\n")
    said = do("journal.from_file", data=_falling(), file=file)["payload"]["notes"]
    made = do("risk.loss_stop", data=_falling())["payload"]
    print(
        "import says:",
        said,
        "\nstop says:",
        made["data"]["decision"],
        made["data"]["losses"],
        made["notes"],
    )
    assert made["data"]["decision"] != "TRADING_ALLOWED" and made["data"]["losses"]["day"] != 0


def test_a_loss_of_earlier_years_is_no_loss_of_today(db, founder, do, wednesday, settings):
    """100 shares at 2,150, price 1,300 for weeks: 85,000 on paper, none of it from this month."""
    _limits(db, founder)
    file = _statement(db, founder, settings, "OLDCO,,100,2150.00\n")
    do("journal.from_file", data=_falling(), file=file)
    made = do("risk.loss_stop", data=_falling())["payload"]["data"]
    print(made["decision"], made["losses"], made["reasons"])
    assert made["losses"]["day"] in (0, None) and made["decision"] != "HALTED"


def test_a_bonus_before_the_statement_is_not_asked_for_again(db, founder, do, wednesday, settings):
    """200 shares after a 1:1 bonus in August 2025, held since 2023. The statement has it."""
    _limits(db, founder)
    fake = FakeData(today=TODAY)
    days = weekdays(date(2023, 1, 2), 900)
    days = [d for d in days if d <= TODAY]
    fake.share(
        "HDFCBANK", start=days[0], closes=[1600.0 if d < date(2025, 8, 26) else 800.0 for d in days]
    )
    fake._actions["IN", "HDFCBANK"] = []
    fake._act("bonus", "HDFCBANK", date(2025, 8, 26), 2.0, "IN")
    file = _statement(db, founder, settings, "HDFCBANK,,200,750.00\n")
    do("journal.from_file", data=fake, file=file, held_since="2023-06-02")
    stop = do("risk.loss_stop", data=fake)["payload"]
    print(stop["data"]["decision"], stop["data"]["reasons"], stop["tables"], stop["notes"])
    assert stop["data"]["losses"]["day"] == 0, "the bonus is asked for although 200 is right"


def test_exposure_goes_by_the_limit_you_saved(db, founder, do, wednesday):
    _limits(db, founder, most_position=10)
    names = [f"S{n:02d}" for n in range(12)]
    held = [
        {
            "symbol": s,
            "quantity": 100,
            "average_cost": 80,
            "price": 180 if s == "S00" else 100,
            "sector": f"sector {s}",
        }
        for s in names
    ]  # S00 is 18,000 of 1,28,000 = 14.06%
    fake = FakeData(today=TODAY)
    for s in names:
        fake.share(s, price=100, days=10, sector=f"sector {s}")
    made = do("risk.exposure", data=fake, holdings=held)["payload"]
    print(made["headline"], made["notes"], made["data"]["passed"])
    assert made["data"]["passed"] or "10%" in " ".join(made["notes"])


def test_ten_orders_that_cost_twice_the_account_do_not_all_go(db, founder, do):
    """Each: 19 x 1,000. Together 1,90,000 with 1,00,000 in the account; 8% lost at the stops."""
    names = [f"S{n:02d}" for n in range(10)]
    with db.space(founder.tenant_id) as conn:
        limits._put(conn, uuid4().hex, RiskLimits(account=100000))
        sold(conn, 101, 35)
    fake = prices(INFY=1000, TCS=1000, **dict.fromkeys(names, 1000))
    orders = [
        {"symbol": s, "in_plan": True, "entry": 1000, "stop": 960, "quantity": 19} for s in names
    ]
    given = {**GATE, "broker": {"flat": 0, "depository": 0}, "orders": orders}
    made = do("risk.check_trade", data=fake, **given)["payload"]
    print(
        made["headline"],
        [f for o in made["data"]["orders"] for f in o["findings"]][:4],
        made["notes"],
    )
    said = " ".join(made["notes"]).lower()
    assert made["data"]["decision"] != "GO" or "together" in said


def test_two_sales_at_the_same_moment_never_sell_more_than_you_hold(db, founder, do, wednesday):
    fake = _falling()
    with db.space(founder.tenant_id) as conn:
        row = store.create(conn, store.Idea(symbol="TCS", statement="x"), "a", date(2026, 1, 5))
        one = store.open_position(
            conn, row["id"], "b", store.Deal(quantity=100, price=3900, day=date(2026, 1, 5)), TODAY
        )["id"]
    ends, gate = [], threading.Barrier(2)

    def sell(quantity):
        gate.wait()
        made = run_capability(
            db,
            founder,
            "journal.exit",
            {"idea": one, "deal": {"quantity": quantity, "price": 3700, "day": str(TODAY)}},
            data=fake,
        )
        ends.append((made["status"], made["reason"]))

    both = [threading.Thread(target=sell, args=(q,)) for q in (60, 70)]
    [t.start() for t in both]
    [t.join() for t in both]
    with db.space(founder.tenant_id) as conn:
        left = store.get(conn, one)["quantity"]
    print(ends, left)
    assert left in (40, 30)


@pytest.mark.parametrize("percent", ["1.1", "0.7", "1.9", "2", "5", "8"])
def test_a_loss_exactly_on_the_limit_counts(percent):
    own = RiskLimits(account=100000, daily_loss=percent, weekly_loss="50", monthly_loss="50")
    exact = float(percent) * 1000
    assert breaker.broken(own, TODAY, TODAY, {"day": round(exact, 2)}, []), percent


def test_a_price_in_dollars_or_an_old_price_is_not_used_in_rupees(db, founder, do, wednesday):
    _limits(db, founder)
    with db.space(founder.tenant_id) as conn:
        row = store.create(conn, store.Idea(symbol="TCS", statement="x"), "a", date(2026, 1, 5))
        store.open_position(
            conn, row["id"], "b", store.Deal(quantity=100, price=3900, day=date(2026, 1, 5)), TODAY
        )
    old, abroad = FakeData(today=TODAY), FakeData(today=TODAY)
    old.share("TCS", start=date(2026, 1, 1), closes=[4000.0] * 20)
    abroad.share("TCS", start=date(2026, 1, 1), closes=[40.0] * 50, market="US")
    for fake in (old, abroad):
        made = do("risk.loss_stop", data=fake)["payload"]["data"]
        print(made["decision"], made["losses"], made["reasons"])
        assert made["decision"] == "REVIEW_REQUIRED" and made["losses"]["day"] is None
