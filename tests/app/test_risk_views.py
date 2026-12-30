"""Market posture, the check of a broker's trade file and the risk center."""

from __future__ import annotations

from datetime import date, timedelta
from uuid import uuid4

import pytest

from finbuzz.services import saving
from finbuzz.services.risk import limits, posture
from finbuzz.services.risk.limits import RiskLimits
from finbuzz.services.theses import store

from .fake_data import FakeData
from .service_help import run_capability


@pytest.fixture
def do(db, founder):
    def run(name: str, data=None, **given) -> dict:
        made = run_capability(db, founder, f"risk.{name}", given, data=data or FakeData())
        return made["result"] | {"reason": made["reason"]}

    return run


def answer(result: dict) -> dict:
    assert result["payload"], result["reason"]
    return result["payload"]["data"]


# Upstream's calculate_exposure.py: composite, ceiling and recommendation for the same scores.
FULL = {"regime": 80, "top_risk": 65, "breadth": 70, "uptrend": 60, "institutional": 50,
        "sector": 55, "theme": 65, "ftd": 70}  # fmt: skip


@pytest.mark.parametrize(
    ("scores", "score", "most", "said"),
    [
        (FULL, 67.0, 72, "NEW_ENTRY_ALLOWED"),
        ({"regime": 60, "top_risk": 35, "breadth": 45}, 47.91666666666667, 46, "REDUCE_ONLY"),
        ({"breadth": 90, "uptrend": 90}, 70.0, 76, "REDUCE_ONLY"),
        ({"regime": 80, "top_risk": 20, "breadth": 70}, 57.5, 59, "CASH_PRIORITY"),
    ],
)
def test_the_posture_matches_upstream(do, scores, score, most, said) -> None:
    data = answer(do("posture", **scores))
    assert data["score"] == pytest.approx(score)
    assert (data["ceiling"], data["posture"]) == (most, said)


def test_ud_05_without_scores_there_is_no_ceiling(do) -> None:
    for scores in ({}, {"uptrend": 90, "theme": 90}):
        made = do("posture", **scores)
        assert made["payload"] is None and "no ceiling" in made["reason"]


def test_a_missing_main_score_is_said_and_it_is_marked_as_an_opinion(do) -> None:
    made = do("posture", regime=80, breadth=80)
    assert made["status"] == "partial" and made["output_class"] == "security_opinion"


def test_the_status_of_the_market_caps_the_posture(do) -> None:
    assert answer(do("posture", **FULL, status="correction"))["posture"] == "REDUCE_ONLY"
    assert answer(do("posture", **FULL, status="correction"))["ceiling"] == 20
    caps = [posture.status_cap("confirmed uptrend", n) for n in (4, 5, 14, 15, None)]
    assert caps == [40, 60, 60, 80, 60]
    assert posture.status_cap("under pressure", 4) == 20


# A broker's trade file

BOOK = """symbol,isin,trade_date,trade_type,quantity,price,trade_id,order_execution_time,charges
INFY,X,2026-01-05,buy,10,1500,1,2026-01-05T10:00:00,10
INFY,X,2026-01-06,buy,10,1400,2,2026-01-06T10:00:00,10
INFY,X,2026-01-07,sell,20,1420,3,2026-01-07T10:00:00,20
TCS,X,2026-01-07,buy,1,3000,4,2026-01-07T11:00:00,0
TCS,X,2026-01-20,sell,1,3300,5,2026-01-20T11:00:00,0
TCS,X,2026-01-20,sell,1,3300,5,2026-01-20T11:00:00,0
SBIN,X,2026-01-21,sell,5,700,6,2026-01-21T11:00:00,0
"""


def test_a_trade_file_adds_up_and_shows_habits(do) -> None:
    # INFY: 10 x -80 and 10 x +20, less 40. TCS: +300.
    made = do("trade_coach", trades=BOOK, account=50000, stated_result=-300)
    data = answer(made)
    assert float(data["gross"]) == -300 and float(data["net"]) == -340
    assert data["trades"] == 3 and data["wins"] == 2 and data["differs"] is False
    assert data["broken"] == [["2026-01-07", "INFY", "loss above your limit", -640]]
    groups = {g[0]: g[1:] for rows in data["groups"].values() for g in rows}
    assert groups["bought below your average"][:3] == [1, 100, 180]
    assert groups["within a day of a loss"][0] == 1
    # The sale without a purchase is named and gives no result.
    assert made["status"] == "partial" and data["unmatched"] == ["SBIN"]
    assert "1 rows were there twice" in str(made["payload"]["notes"])


def test_a_file_that_does_not_match_the_broker_says_so(do) -> None:
    made = do("trade_coach", trades=BOOK, stated_result=500)
    assert made["reason_code"] == "does_not_add_up" and answer(made)["differs"] is True


@pytest.mark.parametrize(
    ("text", "says"),
    [
        ("symbol,date,side\nA,2026-01-01,buy", "quantity, price"),
        ("symbol,date,side,qty,price\nA,2026-01-01,hold,1,1", "row 2: the side"),
        ("symbol,date,side,qty,price\nA,2026-13-01,buy,1,1", "row 2: the day"),
        ("symbol,date,side,qty,price\nA,2026-01-01,buy,NaN,1", "row 2: a number"),
        ("symbol,date,side,qty,price\nA,2026-01-01,buy,-5,1", "row 2: quantity"),
    ],
)
def test_a_bad_row_is_named_and_nothing_is_guessed(do, text, says) -> None:
    made = do("trade_coach", trades=text)
    assert made["payload"] is None and says in made["reason"]


def test_a_sale_of_older_shares_does_not_swallow_the_next_purchase(do) -> None:
    text = (
        "symbol,date,side,qty,price\nA,2026-01-05,sell,10,90\n"
        "A,2026-01-06,buy,10,100\nA,2026-01-09,sell,10,110"
    )
    made = do("trade_coach", trades=text)
    assert float(answer(made)["gross"]) == 100 and answer(made)["unmatched"] == ["A"]


def test_newest_first_and_indian_numbers_are_read(do) -> None:
    text = (
        'Date,Symbol,Buy/Sell,Qty,Price\n09-01-2026,INFY,S,10,"1,550.50"\n05-01-2026,INFY,B,10,1500'
    )
    assert float(answer(do("trade_coach", trades=text))["gross"]) == 505


def test_intraday_short_sales_count_and_overnight_ones_only_for_futures(do) -> None:
    head = "symbol,date,side,qty,price\n"
    day = head + "A,2026-01-05,sell,10,100\nA,2026-01-05,buy,10,90"
    night = head + "A,2026-01-05,sell,10,100\nA,2026-01-06,buy,10,90"
    assert float(answer(do("trade_coach", trades=day))["gross"]) == 100
    assert do("trade_coach", trades=night)["payload"] is None
    assert float(answer(do("trade_coach", trades=night, kind="futures"))["gross"]) == 100


def test_without_charges_no_result_after_them_is_claimed(do) -> None:
    trades = ("symbol,trade_date,trade_type,quantity,price\n"
              "INFY,2026-11-02,buy,10,1096\nINFY,2026-11-09,sell,10,1081")  # fmt: skip
    made = do("trade_coach", trades=trades)["payload"]
    facts = {f["label"]: f["value"] for f in made["facts"]}
    assert "-₹150 before charges" in made["headline"] and facts["Charges"] == "not known"
    assert "Result after charges" not in facts and made["data"]["net"] is None
    made = do("trade_coach", trades=trades, charges=0)["payload"]
    assert "-₹150 after charges" in made["headline"]


# The center


def key() -> str:
    return uuid4().hex


def test_the_center_shows_every_part_and_names_what_is_missing(do, db, founder) -> None:
    today = saving.local_day("IN")
    with db.space(founder.tenant_id) as conn:
        limits._put(conn, key(), RiskLimits(account=45000))
        for symbol, stop in (("AAA", 95), ("BBB", None)):
            idea = store.Idea(symbol=symbol, statement="x", stop=stop, sector="IT")
            row = store.create(conn, idea, key(), today - timedelta(60))
            bought = store.Deal(quantity=100, price=100, day=today - timedelta(3))
            store.open_position(conn, row["id"], key(), bought, today)
    fake = FakeData()
    start = date.today() - timedelta(40)
    days = sum((start + timedelta(n)).weekday() < 5 for n in range(41))
    for symbol in ("AAA", "BBB"):
        fake.share(symbol, start=start, days=days)
    fake.event("results", date.today() + timedelta(2), "Results", "AAA")

    made = do("center", fake, cash=5000)
    data = answer(made)
    [lost] = [f for f in made["payload"]["facts"] if "at the stops" in f["label"]]
    assert lost["value"] == 500 and "1 of 2 trades" in lost["label"]
    assert sum(data["open_risk"].values()) == 500 and data["without_stop"] == ["BBB"]
    assert data["loss_stop"]["decision"] == "TRADING_ALLOWED" and data["gaps"] == {}
    assert {p["what"] for p in data["exposure"]["passed"]} == {"holding", "sector"}
    assert data["events"]["with_event"] == ["AAA"] and data["switch"]["allowed"] is False
    assert sorted(data["reviews_due"]) == ["AAA", "BBB"]

    made = do("center")
    assert made["status"] == "partial" and set(answer(made)["gaps"]) == {"Exposure", "Events"}
    assert answer(made)["loss_stop"]["decision"] == "REVIEW_REQUIRED"


def test_no_loss_is_claimed_when_no_trade_has_a_stop(do, db, founder) -> None:
    today = saving.local_day("IN")
    with db.space(founder.tenant_id) as conn:
        row = store.create(conn, store.Idea(symbol="AAA", statement="x"), key(), today)
        store.open_position(
            conn, row["id"], key(), store.Deal(quantity=5, price=9, day=today), today
        )
    [lost] = [f for f in do("center")["payload"]["facts"] if "every stop" in f["label"]]
    assert lost["value"] == "not known" and "no open trade has a stop" in lost["how"].lower()


def test_the_center_of_an_empty_space_does_not_say_all_is_well(do) -> None:
    made = do("center")
    assert made["status"] == "partial" and "Loss stop" in answer(made)["gaps"]
    assert "not known" in made["payload"]["headline"]


def test_one_trade_is_not_trades_and_no_stop_is_none(do, db, founder) -> None:
    today = saving.local_day("IN")
    with db.space(founder.tenant_id) as conn:
        row = store.create(conn, store.Idea(symbol="AAA", statement="x"), key(), today)
        store.open_position(
            conn, row["id"], key(), store.Deal(quantity=5, price=9, day=today), today
        )
    shown = do("center")["payload"]
    assert shown["headline"].startswith("1 open trade. ")
    [held] = next(t["rows"] for t in shown["tables"] if t["title"] == "Open trades")
    assert held[3] == "none" and held[4] is None


def test_the_center_says_what_the_exposure_could_not_verify(do, db, founder) -> None:
    today = saving.local_day("IN")
    with db.space(founder.tenant_id) as conn:
        limits._put(conn, key(), RiskLimits(account=100000))
        idea = store.Idea(symbol="NIFTYBEES", statement="x", stop=95, sector="IT")
        row = store.create(conn, idea, key(), today - timedelta(60))
        bought = store.Deal(quantity=10, price=100, day=today - timedelta(3))
        store.open_position(conn, row["id"], key(), bought, today)
    fake = FakeData()
    start = date.today() - timedelta(40)
    days = sum((start + timedelta(n)).weekday() < 5 for n in range(41))
    fake.share("NIFTYBEES", start=start, days=days, kind="etf")
    fake.event("results", date.today() + timedelta(2), "Results", "AAA")
    made = do("center", fake, cash=5000)
    assert "Contents not verified: NIFTYBEES" in str(made["payload"]["notes"])
    assert made["status"] == "partial"


def test_an_uptrend_that_resumed_has_the_originals_cap(do) -> None:
    assert posture.status_cap("confirmed uptrend", None, True) == 80
    assert posture.status_cap("confirmed uptrend", 2, True) == 80
    assert posture.status_cap("under pressure", None, True) == 60
    assert posture.status_cap("correction", None, True) == 20
    made = answer(do("posture", **FULL, status="confirmed uptrend", resumed=True))
    assert made["ceiling"] == min(80, answer(do("posture", **FULL))["ceiling"])
