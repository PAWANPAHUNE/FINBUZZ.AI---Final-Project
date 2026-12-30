"""Position size and true cost. Values marked "upstream" come from the original scripts."""

from __future__ import annotations

import csv
from datetime import date, timedelta
from pathlib import Path
from uuid import uuid4

import pytest

from finbuzz.data.contracts import DataGap
from finbuzz.services import saving
from finbuzz.services.registry import get
from finbuzz.services.risk import limits
from finbuzz.services.risk.limits import RiskLimits
from finbuzz.services.theses import store

from .fake_data import FakeData, weekdays
from .service_help import run_capability

UPSTREAM = (
    Path(__file__).parents[2] / "upstream/claude-trading-skills/skills/volatility-target-sizer"
    "/assets/sample_prices_synthetic.csv"
)
# Rates given by the test, so it does not change when the law does.
RATES = {"stt_buy": 0.1, "stt_sell": 0.1, "exchange": 0.00297, "sebi": 0.0001, "stamp_buy": 0.015,
         "gst": 18}  # fmt: skip
FREE = dict.fromkeys(RATES, 0)
NO_COST = {"rates": FREE, "broker": {"percent": 0, "depository": 0}}
"""A broker that takes nothing, to compare with the original scripts, which count no charges."""


@pytest.fixture
def do(db, founder):
    def run(name: str, data=None, **given) -> dict:
        made = run_capability(db, founder, f"risk.{name}", given, data=data or FakeData())
        return made["result"] | {"reason": made["reason"]}

    return run


def answer(result: dict) -> dict:
    assert result["payload"], result["reason"]
    return result["payload"]["data"]


def test_upstream_fixed_fraction(do) -> None:
    # position_sizer.py --account-size 500000 --entry 1500 --stop 1425 --risk-pct 1
    data = answer(do("position_size", account=500000, entry=1500, stop=1425, **NO_COST))
    assert data["shares"] == 66 and float(data["loss"]) == 4950


def test_upstream_average_range(do) -> None:
    # position_sizer.py ... --atr 31.237 --atr-multiplier 2: 80 shares, risk 4997.60
    given = {
        "account": 500000,
        "entry": 1500,
        "method": "atr",
        "atr": 31.237,
        **NO_COST,
    }
    data = answer(do("position_size", **given, price_step=0.01))
    assert data["shares"] == 80 and float(data["loss"]) == pytest.approx(4997.6, abs=1)
    assert float(data["stop"]) * 100 == int(float(data["stop"]) * 100)


def test_upstream_sector_limit(do) -> None:
    data = answer(do("position_size", account=100000, entry=155, stop=148.5, most_position=10,
                     most_sector=30, sector_now=22, **NO_COST))  # fmt: skip
    assert data["shares"] == 51 and data["binding"] == "sector limit"


def test_upstream_kelly_without_a_stop(do) -> None:
    data = answer(do("position_size", account=100000, entry=100, method="kelly", win_rate=55,
                     average_win=2.5, average_loss=1, **NO_COST))  # fmt: skip
    assert data["shares"] == 185


def test_kelly_never_risks_more_than_you_may_lose(do) -> None:
    # The use check of 25 December: 332 shares, 5.20% of the account at the stop, with 1% entered.
    given = {"account": 500000, "entry": 1500, "stop": 1425, "method": "kelly", "win_rate": 55,
             "average_win": 8, "average_loss": 4}  # fmt: skip
    made = do("position_size", **given, risk_percent=1, **NO_COST)
    assert answer(made)["shares"] == 66 and float(answer(made)["loss"]) <= 5000
    assert "you may lose at most counts" in str(made["payload"]["notes"])
    less = do("position_size", **given, risk_percent=1, kelly_part=2, **NO_COST)
    assert answer(less)["shares"] < 66 and "at most counts" not in str(less["payload"]["notes"])
    without = do("position_size", **{**given, "stop": None}, **NO_COST)
    assert "Enter a stop to limit it" in str(without["payload"]["notes"])


def test_cash_always_limits_where_upstream_buys_more_than_the_account(do) -> None:
    # Upstream answers 3,700 shares, worth 3,70,000, for an account of 1,00,000.
    data = answer(do("position_size", account=100000, entry=100, stop=95, method="kelly",
                     win_rate=55, average_win=2.5, average_loss=1, risk_percent=100,
                     **NO_COST))  # fmt: skip
    assert data["by_risk"] == 3700 and data["shares"] == 1000 and data["binding"] == "cash"


def test_charges_are_part_of_the_risk(do) -> None:
    given = {"account": 500000, "entry": 1500, "stop": 1425}
    data = answer(do("position_size", **given, rates=RATES, broker={"flat": 20}))
    assert data["shares"] < 66 and float(data["loss"]) <= 5000
    assert float(data["charges"]) > 0


def no_rules() -> FakeData:
    fake = FakeData()

    def nothing(name, on=None):
        raise DataGap("no_rule", f"the rule book has no rule {name}")

    fake.rule = nothing
    return fake


def test_without_rates_the_answer_says_charges_are_missing(do) -> None:
    made = do("position_size", no_rules(), account=500000, entry=1500, stop=1425)
    assert "Charges are not counted" in str(made["payload"]["notes"])


def test_a_stop_on_the_wrong_side_and_a_losing_record_are_refused(do) -> None:
    wrong = do("position_size", account=500000, entry=1500, stop=1575)
    assert wrong["payload"] is None and "below the entry" in wrong["reason"]
    losing = do("position_size", account=1e5, entry=100, method="kelly", win_rate=30,
                average_win=1, average_loss=1)  # fmt: skip
    assert "lose money on average" in losing["reason"]


def test_nothing_fits_is_an_answer(do) -> None:
    made = do("position_size", account=1000, entry=1500, stop=1000, **NO_COST)
    assert answer(made)["shares"] == 0 and "Not even one" in made["payload"]["headline"]


def test_whole_lots_only(do) -> None:
    data = answer(do("position_size", account=5000000, entry=1500, stop=1425, lot=75, **NO_COST))
    assert data["shares"] == 600  # 666 by risk, eight lots of 75


def test_the_average_range_comes_from_the_data(do) -> None:
    fake = FakeData()
    fake.share("UPCO", start=date.fromordinal(date.today().toordinal() - 80), days=55, wiggle=1)
    data = answer(do("position_size", data=fake, account=1e6, entry=100, method="atr",
                     symbol="UPCO"))  # fmt: skip
    assert 90 < float(data["stop"]) < 100


def test_upstream_futures(do) -> None:
    # futures_position_sizer.py: NIFTY, 10,00,000, 24000 / 23900, 1%, multiplier 75
    given = {"account": 1000000, "entry": 24000, "stop": 23900, "lot_size": 75}
    made = answer(do("futures_size", **given))
    # Upstream counts no charges.
    assert made["contracts"] == 1 and float(made["loss"]) - float(made["charges"]) == 7500
    short = answer(do("futures_size", **given | {"stop": 24100, "short": True}))
    assert short["contracts"] == 1
    assert answer(do("futures_size", **given, margin=1200000))["contracts"] == 0


def sample() -> list[dict]:
    if not UPSTREAM.exists():
        pytest.skip("the upstream checkout is not in this folder")
    with UPSTREAM.open() as file:
        rows = csv.DictReader(line for line in file if not line.startswith("#"))
        return [{"day": r["date"], "close": float(r["close"])} for r in rows]


def test_upstream_volatility_target(do) -> None:
    # volatility_target_sizer.py on its own sample: realised 0.1666036771801137,
    # raw weight 1.2004536957715637 at a target of 20%, close 109.079.
    data = answer(do("volatility_size", prices=sample(), target=20, most=150, band=10, now=80,
                     account=100000))  # fmt: skip
    assert data["realised"] == pytest.approx(0.1666036771801137, abs=1e-12)
    assert data["raw"] == pytest.approx(1.2004536957715637, abs=1e-12)
    assert data["trade"] == 367 and data["moved"] is True


def test_upstream_volatility_target_with_a_trend(do) -> None:
    data = answer(do("volatility_size", prices=sample(), target=20, most=100, band=5, now=50,
                     account=1000000, trend_days=50))  # fmt: skip
    assert data["average"] == pytest.approx(108.822138, abs=1e-6) and data["weak"] is False
    assert data["after"] == 1 and data["trade"] == 4583


def test_upstream_halves_the_capped_weight_in_a_weak_trend(do) -> None:
    # The original on this series: --target-vol 0.15 --cap 1.0 --band 0.05 --band-mode holdings
    # --current-weight 0.5 --trend-sma 50 --trend-multiplier 0.5. Raw 4.6049, capped 1, final 0.5.
    rows, close = [], 100.0
    for n, day in enumerate(weekdays(date(2025, 1, 1), 80)):
        close *= 1 + (0.003 if n < 60 else -0.004) + (0.002 if n % 2 else -0.002)
        rows.append({"day": str(day), "close": round(close, 4)})
    data = answer(do("volatility_size", prices=rows, target=15, most=100, band=5, now=50,
                     account=1000000, trend_days=50))  # fmt: skip
    assert data["raw"] == pytest.approx(4.604921508353899) and data["weak"] is True
    assert data["average"] == pytest.approx(114.57217, abs=1e-5)
    assert data["after"] == 0.5 and data["trade"] == 0


def test_inside_the_band_nothing_is_traded(do) -> None:
    data = answer(do("volatility_size", prices=sample(), target=20, most=150, band=10, now=115,
                     account=100000))  # fmt: skip
    assert data["moved"] is False and data["trade"] == 0


def test_true_cost_adds_up_and_the_break_even_pays_every_charge(do) -> None:
    given = {"price": 1500, "quantity": 100, "rates": RATES,
             "broker": {"flat": 20, "depository": 0}, "price_step": 0.05}  # fmt: skip
    data = answer(do("true_cost", **given, exit_price=1600))
    # Buy: 20 + STT 150 + 4.46 + 0.15 + stamp 22.50 + GST 4.43. Sell: 20 + 160 + 4.75 + 0.16 + 4.48.
    assert float(data["charges"]) == pytest.approx(201.54 + 189.39, abs=0.02)
    assert float(data["net"]) == pytest.approx(10000 - 390.93, abs=0.02)
    even = float(data["break_even"])
    assert float(answer(do("true_cost", **given, exit_price=even))["net"]) >= 0
    assert float(answer(do("true_cost", **given, exit_price=even - 0.05))["net"]) < 0


def test_true_cost_reads_the_rule_of_that_day_and_says_what_nobody_checked(do) -> None:
    from finbuzz.services.risk.rates import NAMES

    fake = FakeData()
    for name in NAMES["delivery"].values():
        fake.set_rule(name, 0.1, start=date(2024, 1, 1), verified="stt" not in name)
    given = {"price": 100, "quantity": 100}
    made = do("true_cost", data=fake, **given)
    assert "Securities transaction tax" in str(made["payload"]["notes"])
    old = do("true_cost", data=fake, **given, day="2020-01-01")
    assert old["payload"] is None and old["status"] == "missing"


def test_the_price_step_follows_the_rule_or_is_called_an_assumption(do) -> None:
    fake = FakeData()
    steps = [[250, 0.01], [1000, 0.05], [5000, 0.1], [None, 5]]
    fake.set_rule("tick.equity", steps)
    given = {
        "account": 500000,
        "entry": 1500,
        "method": "atr",
        "atr": 31.237,
        **NO_COST,
    }
    made = do("position_size", fake, **given)
    assert float(answer(made)["stop"]) == 1437.5  # 1437.526 on steps of 0.10
    for made in (
        do("position_size", no_rules(), **given),
        do("position_size", fake, **given, segment="option"),
    ):
        assert "taken as 0.05" in str(made["payload"]["notes"])


def test_us_costs_from_typed_fees(do) -> None:
    fees = {"sec_percent": 0.00206, "taf": 0.000195, "taf_most": 9.79}
    given = {"market": "US", "price": 100, "quantity": 1000, "exit_price": 110}
    made = do("true_cost", **given, us_rates=fees, broker={"per_share": 0.005})
    # Commission 5 + 5, SEC fee 2.266 and FINRA fee 0.195, both rounded up to a cent.
    assert float(answer(made)["charges"]) == 12.47
    wrong = [
        ({"us_rates": fees, "broker": {"percent": 1}}, "for a US broker"),
        ({"us_rates": fees, "segment": "future"}, "US futures"),
        ({"rates": FREE}, "Indian rates"),
        ({"us_rates": fees, "market": "IN"}, "do not fit an Indian trade"),
    ]
    for more, why in wrong:
        assert why in do("true_cost", **(given | more))["reason"]


def test_old_prices_are_not_used_for_a_size_of_today(do) -> None:
    fake = FakeData()
    fake.share("OLD", start=date.today() - timedelta(100), days=40, wiggle=1)
    made = do("position_size", fake, account=1e6, entry=100, method="atr", symbol="OLD")
    assert made["payload"] is None and "last price of OLD" in made["reason"]
    made = do("volatility_size", fake, symbol="OLD")
    assert made["payload"] is None and "last price of OLD" in made["reason"]


# Charges, bands and price steps


def test_the_shares_and_their_charges_fit_the_cash(do) -> None:
    given = {"account": 100000, "entry": 100, "stop": 99, "risk_percent": 5, "rates": RATES,
             "broker": {"flat": 20}}  # fmt: skip
    made = do("position_size", **given)
    data = answer(made)
    assert data["binding"] == "cash" and data["shares"] < 1000
    assert float(data["needed"]) <= 100000 < float(data["needed"]) + 101
    fact = next(f for f in made["payload"]["facts"] if f["label"] == "Money needed")
    assert fact["value"] == pytest.approx(float(data["needed"])) and "charges" in fact["how"]
    data = answer(do("position_size", account=100000, entry=100, method="kelly", win_rate=55,
                     average_win=2.5, average_loss=1, kelly_part=100, rates=RATES))  # fmt: skip
    assert float(data["needed"]) <= 37000


def test_the_depository_charge_comes_from_the_rule_or_is_said_to_be_left_out(do) -> None:
    fake = FakeData()
    fake.set_rule("depository.cdsl.sell", 3.5)
    given = {"price": 1500, "quantity": 100, "rates": RATES, "broker": {"flat": 20}}
    made = do("true_cost", fake, **given)
    lines = answer(made)["lines"]
    assert float(lines["Depository charge"]) == 3.5
    assert "Most brokers take more" in str(made["payload"]["notes"])
    typed = do("true_cost", fake, **given | {"broker": {"flat": 20, "depository": 15}})
    assert float(answer(typed)["lines"]["Depository charge"]) == 15
    assert "depository" not in str(typed["payload"]["notes"])
    left_out = do("true_cost", no_rules(), **given)
    assert "depository charge on a sale is left out" in str(left_out["payload"]["notes"])
    intraday = do("true_cost", fake, **given, segment="intraday")
    assert "depository" not in str(intraday["payload"]["notes"])


def test_the_break_even_price_fits_the_steps_on_both_sides_of_a_price_band(do) -> None:
    fake = FakeData()
    fake.set_rule("tick.equity", [[250, 0.01], [1000, 0.05], [5000, 0.1], [None, 5]])
    given = {"price": 999.95, "quantity": 7, "rates": RATES, "broker": {"flat": 20}}
    made = do("true_cost", fake, **given)
    even = answer(made)["break_even"]
    assert float(even) > 1000 and float(even) * 10 == pytest.approx(round(float(even) * 10))
    assert "coarser" in str(made["payload"]["notes"])
    within = do("true_cost", fake, **given | {"price": 500})
    assert "coarser" not in str(within["payload"]["notes"])


def test_an_option_says_that_the_tax_on_exercise_is_not_in_the_sheet(do) -> None:
    made = do("true_cost", price=100, quantity=75, segment="option", broker={"flat": 20})
    notes = str(made["payload"]["notes"])
    assert "exercise" in notes and "0.15% " in notes
    made = do("true_cost", no_rules(), price=100, quantity=75, segment="option", rates=RATES)
    assert "exercise" in str(made["payload"]["notes"])


def test_a_stop_beyond_the_price_band_is_said(do) -> None:
    given = {"account": 500000, "entry": 1500, "stop": 1425, **NO_COST}

    def notes(**more) -> str:
        return " ".join(do("position_size", **given | more)["payload"]["notes"])

    assert "beyond the band of 2%" in notes(band=2) and "from the entry" in notes(band=2)
    assert "beyond the band" not in notes(band=5)
    said = notes()
    assert "price band is not known" in said and "Price bands:" in said
    assert "band" not in notes(market="US", rates=None, broker=None,
                               us_rates={"sec_percent": 0, "taf": 0})  # fmt: skip


def test_large_numbers_are_written_the_indian_way(do) -> None:
    made = do("position_size", account=1e10, entry=10, stop=9, **NO_COST)
    assert "10,00,00,000 shares" in made["payload"]["headline"]
    made = do("volatility_size", prices=sample(), target=20, most=150, band=10, now=80,
              account=1e9)  # fmt: skip
    assert "36,71,226 shares" in made["payload"]["headline"], made["payload"]["headline"]


def test_an_entry_outside_the_band_is_said_when_the_last_close_is_known(do) -> None:
    fake = FakeData()
    start = date.today() - timedelta(70)
    days = [d for d in weekdays(start, 80) if d <= date.today()]
    fake.share("UPCO", start=start, closes=[100 + n % 3 for n in range(len(days))])
    given = {"account": 1e6, "method": "atr", "symbol": "UPCO", **NO_COST}

    def notes(**more) -> str:
        return " ".join(do("position_size", fake, **given | more)["payload"]["notes"])

    assert "The entry of UPCO is" in notes(entry=150) and "outside" in notes(entry=150)
    assert "The entry of UPCO is" in notes(entry=108, band=5)
    assert "The entry of UPCO is" not in notes(entry=101)
    typed = do("position_size", account=500000, entry=1500, stop=1425, **NO_COST)
    assert "not compared with the market" in " ".join(typed["payload"]["notes"])


def test_a_broker_without_a_brokerage_is_said(do) -> None:
    given = {"price": 1500, "quantity": 100, "rates": RATES}
    for broker, said in [({"depository": 15}, True), ({}, True), ({"most": 20}, True),
                         ({"flat": 0}, False), ({"percent": 0}, False)]:  # fmt: skip
        notes = str(do("true_cost", **given, broker=broker)["payload"]["notes"])
        assert ("Brokerage is counted as zero" in notes) is said, broker


# Honest labels, and your saved limits


def shown(result: dict, label: str) -> dict:
    return next(f for f in result["payload"]["facts"] if f["label"] == label)


def test_a_missing_charge_makes_the_size_partial_and_the_labels_say_so(do) -> None:
    given = {"account": 500000, "entry": 1500, "stop": 1425}
    full = do("position_size", **(given | NO_COST))
    assert full["status"] == "ok"
    assert shown(full, "Loss at the stop")["how"] == "(entry - stop) x shares + charges"

    none = do("position_size", no_rules(), **given)
    assert none["status"] == "partial" and none["reason_code"] == "charges_missing"
    for label in ("Loss at the stop", "Money needed"):
        assert shown(none, label)["how"].endswith("charges are not known and not counted")

    some = do("position_size", **(given | {"rates": FREE, "broker": {"depository": 0}}))
    assert some["status"] == "partial"
    assert shown(some, "Loss at the stop")["how"].endswith("+ charges without brokerage")


def test_a_cost_without_the_brokerage_is_partial(do) -> None:
    given = {"price": 1500, "quantity": 10, "rates": FREE}
    assert do("true_cost", **(given | {"broker": {"depository": 0}}))["status"] == "partial"
    assert do("true_cost", **(given | NO_COST))["status"] == "ok"


@pytest.fixture
def saved(db, founder):
    def put(**own) -> None:
        with db.space(founder.tenant_id) as conn:
            limits._put(conn, uuid4().hex, RiskLimits(**own))

    return put


def test_the_size_keeps_to_your_saved_limits(do, saved) -> None:
    given = {"account": 500000, "entry": 1500, "stop": 1485, **NO_COST}
    assert answer(do("position_size", **given))["shares"] == 333
    saved(account=500000, risk_per_trade=1, most_position=20)
    made = do("position_size", **given)
    assert answer(made)["shares"] == 66 and answer(made)["binding"] == "saved position limit"
    # A larger account or risk typed here does not go round what you saved.
    more = given | {"account": 5000000, "risk_percent": 5, "stop": 1400}
    made = do("position_size", **more)
    assert answer(made)["shares"] == 50
    assert "saved limit of ₹5,000 for one trade" in " ".join(made["payload"]["notes"])
    # And it is named as what sets the size, not the risk that was typed.
    assert answer(made)["binding"] == "saved limit for one trade"
    assert made["payload"]["headline"].endswith("the limit is your saved limit for one trade.")
    assert made["payload"]["tables"][0]["rows"][0] == ["saved limit for one trade", 50]
    # A smaller one counts.
    assert answer(do("position_size", **(given | {"most_position": 10})))["shares"] == 33


def test_the_saved_percent_counts_when_none_is_entered(do, saved) -> None:
    """The form filled it in and a program did not, so the same trade had two sizes."""
    given = {"account": 500000, "entry": 1500, "stop": 1425, **NO_COST}
    assert answer(do("position_size", **given))["shares"] == 66
    saved(account=500000, risk_per_trade=2, most_position=100)
    made = do("position_size", **given)
    assert answer(made)["shares"] == 133
    assert "your saved 2% for one trade counts" in " ".join(made["payload"]["notes"])
    assert answer(do("position_size", **given, risk_percent=1))["shares"] == 66
    lots = {"account": 500000, "entry": 4000, "stop": 3905, "lot_size": 50}
    assert answer(do("futures_size", **lots))["contracts"] == 2


def test_limits_of_another_market_do_not_count(do, saved) -> None:
    saved(account=1000, market="US")
    given = {"account": 500000, "entry": 1500, "stop": 1485, **NO_COST}
    assert answer(do("position_size", **given))["shares"] == 333


def test_futures_keep_to_your_saved_limits(do, saved) -> None:
    """Without charges these would be 50 and 25."""
    given = {"account": 1000000, "entry": 100, "stop": 98, "lot_size": 100, "margin": 100}
    assert answer(do("futures_size", **given))["contracts"] == 48
    saved(account=1000000, risk_per_trade=0.5, most_position=100)
    assert answer(do("futures_size", **given))["contracts"] == 24
    saved(account=1000000, risk_per_trade=1, most_position=20)
    assert answer(do("futures_size", **given))["contracts"] == 20


def test_a_size_reads_your_limits_so_no_outside_app_may_ask_for_it() -> None:
    assert all(get(name).private for name in ("risk.position_size", "risk.futures_size"))


# What you hold already, the charges of futures, and ETFs


def hold(db, founder, symbol: str, quantity: int, price: float, stop=None) -> None:
    today = saving.local_day("IN")
    with db.space(founder.tenant_id) as conn:
        idea = store.Idea(symbol=symbol, statement=uuid4().hex, stop=stop)
        row = store.create(conn, idea, uuid4().hex, today)
        deal = store.Deal(quantity=quantity, price=price, day=today)
        store.open_position(conn, row["id"], uuid4().hex, deal, today)


def test_shares_you_hold_count_in_the_limit_for_one_share(do, db, founder) -> None:
    """20% of 5,00,000 is 1,00,000. 50 x 1,500 = 75,000 are held, so 25,000 are left: 16 shares."""
    with db.space(founder.tenant_id) as conn:
        limits._put(conn, uuid4().hex, RiskLimits(account=500000))
    hold(db, founder, "INFY", 50, 1400)
    given = {"account": 500000, "entry": 1500, "stop": 1450, **NO_COST}
    made = do("position_size", symbol="INFY", **given)
    assert answer(made)["shares"] == 16 and answer(made)["binding"] == "saved position limit"
    assert any("You hold INFY already" in n for n in made["payload"]["notes"])
    assert answer(do("position_size", symbol="TCS", **given))["shares"] == 66
    without = do("position_size", **given)
    assert any("Enter the symbol too" in n for n in without["payload"]["notes"])


def test_the_risk_of_shares_you_hold_is_taken_off_the_limit(do, db, founder) -> None:
    """1% of 5,00,000 is 5,000. 40 x 100 are lost at the stop of what is held: 1,000 are left."""
    with db.space(founder.tenant_id) as conn:
        limits._put(conn, uuid4().hex, RiskLimits(account=500000, most_position=100))
    hold(db, founder, "INFY", 40, 1500, stop=1400)
    given = {"account": 500000, "entry": 1500, **NO_COST}
    made = do("position_size", symbol="INFY", stop=1400, **given)
    assert answer(made)["shares"] == 10
    assert any("₹4,000 of it at its stop" in n for n in made["payload"]["notes"])
    assert answer(do("position_size", symbol="INFY", stop=1400, risk_percent=0.1, **given))[
        "shares"
    ] == 5  # fmt: skip
    hold(db, founder, "INFY", 20, 1500, stop=1400)
    none = do("position_size", symbol="INFY", stop=1400, **given)
    assert answer(none)["shares"] == 0 and "Not even one lot" in none["payload"]["headline"]
    hold(db, founder, "TCS", 1, 1500)
    bare = do("position_size", symbol="TCS", stop=1400, **given)
    assert any("TCS has no stop" in n for n in bare["payload"]["notes"])


def test_money_in_open_trades_is_not_free(do, db, founder) -> None:
    """4,80,000 of 5,00,000 are invested: 20,000 are left, 200 shares at 100."""
    hold(db, founder, "TCS", 160, 3000)
    given = {"account": 500000, "symbol": "INFY", "entry": 100, "stop": 90, **NO_COST}
    made = answer(do("position_size", **given))
    assert made["shares"] == 200 and made["binding"] == "cash"
    assert answer(do("position_size", cash=30000, **given))["shares"] == 300


def test_futures_count_their_charges_and_say_when_they_are_not_whole(do) -> None:
    """Two contracts lose 9,880 before charges and more than 10,000 with them."""
    given = {"account": 1000000, "entry": 24000, "stop": 23924, "lot_size": 65, "risk_percent": 1}
    made = do("futures_size", **given)
    assert answer(made)["contracts"] == 1 and made["status"] == "partial"
    assert 4940 < float(answer(made)["loss"]) <= 10000
    assert any("Brokerage is counted as zero" in n for n in made["payload"]["notes"])


def test_us_futures_are_sized_without_their_charges(do) -> None:
    """10 x 50 x 1 = 500 for each contract, and nobody knows the fees here."""
    given = {"account": 100000, "entry": 5000, "stop": 4990, "lot_size": 50, "market": "US"}
    made = do("futures_size", **given)
    assert answer(made)["contracts"] == 2 and made["status"] == "partial"
    assert any("Charges are not counted" in n for n in made["payload"]["notes"])


def cost(do, **more) -> tuple[float, str]:
    """The tax on both orders of 1,000 units at 250, and what is said."""
    made = do("true_cost", price=250, quantity=1000, exit_price=250, broker={"flat": 0}, **more)
    [tax] = [r[3] for r in made["payload"]["tables"][0]["rows"] if r[0] == "STT"]
    return tax, " ".join(made["payload"]["notes"])


def test_an_etf_pays_its_own_tax(do) -> None:
    """0.001% of 2,50,000 is 2.50, a whole rupee amount. A share pays 250 twice."""
    tax, said = cost(do, etf=True)
    assert tax in (2, 3) and "ETF, when you sell" in said and "Not yet checked" in said
    assert "gold" in said
    tax, said = cost(do)
    assert tax == 500 and "An ETF pays far less" in said
    tax, said = cost(do, etf=False)
    assert tax == 500 and "ETF" not in said
    assert cost(do, etf=True, segment="intraday")[0] == cost(do, segment="intraday")[0]


def test_an_etf_is_known_by_its_name_when_a_size_is_worked_out(do) -> None:
    given = {"account": 500000, "entry": 250, "stop": 240, "broker": {"flat": 0, "depository": 0}}
    etf, share = (do("position_size", symbol=s, **given) for s in ("NIFTYBEES", "INFY"))
    assert any("Counted as an ETF" in n for n in etf["payload"]["notes"])
    assert float(answer(etf)["loss"]) / answer(etf)["shares"] < (
        float(answer(share)["loss"]) / answer(share)["shares"]
    )
