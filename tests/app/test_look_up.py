"""Looking up as a person does: plain questions, plain names, and why something is missing."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from finbuzz.data import quality, rulebook, titles
from finbuzz.data.contracts import DataGap
from finbuzz.data.order import series

from .fake_data import FakeData, weekdays
from .service_help import run_capability
from .test_data_services import START, TODAY, _table, data, do  # noqa: F401

DAYS = "Every day, newest first"


def says(do, question: str, **more) -> dict:  # noqa: F811
    found = do("data.rule", {"question": question, **more})
    assert found["payload"], found["reason"]
    return found["payload"]


# Rules


@pytest.mark.parametrize(
    ("question", "part"),
    [("Is 26 January 2026 a trading holiday?", "the exchange is closed, it is a trading holiday"),
     ("Is the market open on 26 January 2026?",
      "Monday, 26 Jan 2026 (Republic Day): the exchange is closed"),
     ("Was 24 January 2026 a trading day?", "it is a weekend"),
     ("trading holiday on 27 January 2026", "the exchange is open")],
)  # fmt: skip
def test_a_day_is_open_or_closed(do, data, question, part) -> None:  # noqa: F811
    data.holiday(date(2026, 1, 26))
    assert part in says(do, question)["headline"]


def test_a_price_on_a_listed_holiday_is_no_proof_that_it_was_open(do) -> None:  # noqa: F811
    """Found in the app: "the exchange is open" above a list that names the day as a holiday."""
    found = do("data.rule", {"question": "Is 26 January 2026 a trading holiday?"})
    said = found["payload"]["headline"]
    assert "cannot tell which is right" in said and "is open" not in said
    assert (found["status"], found["reason_code"]) == ("partial", "holiday_disputed")


def test_the_holidays_of_a_year_are_listed_as_days(do) -> None:  # noqa: F811
    made = says(do, "trading holidays in 2025")
    assert made["headline"].startswith("13 weekdays of 2025 are trading holidays in India")
    rows = made["tables"][0]["rows"]
    assert rows[0] == ["2025-02-26", "Wednesday", ""] and len(rows) == 13
    unknown = do("data.rule", {"question": "trading holidays in 2031"})
    assert unknown["payload"] is None and unknown["reason_code"] == "no_rule_for_day"


@pytest.mark.parametrize(
    ("question", "part"),
    [("expiry day of Nifty options", "NSE futures and options: Tuesday"),
     ("When do Bank Nifty contracts expire?", "NSE futures and options: Tuesday"),
     ("weekly expiry of Sensex", "BSE futures and options: Thursday"),
     ("How much long-term gain on shares is tax free?", "₹1,25,000 a year"),
     ("LTCG exemption", "₹1,25,000 a year"),
     ("tax on dividends", "like your other income, at your own rate"),
     ("lot size of Nifty 50", "Lot size of Nifty 50: 65 shares"),
     ("repo rate", "Repo rate of the RBI: 6% a year")],
)  # fmt: skip
def test_a_plain_question_gets_a_plain_answer(do, question, part) -> None:  # noqa: F811
    made = says(do, question, on="2026-12-10")
    assert part in made["headline"], made["headline"]
    assert "." not in made["headline"].split(": ")[1].replace("(", "").split(",")[0]


def test_a_weekly_expiry_that_there_may_not_be_is_not_promised(do) -> None:  # noqa: F811
    made = says(do, "weekly expiry of Bank Nifty", on="2026-12-10")
    assert "Indices with a weekly expiry" in made["headline"]
    assert "Each exchange may have weekly contracts on one index only" in str(made["notes"])
    assert "on one index only" not in str(says(do, "repo rate", on="2026-12-10")["notes"])


def test_every_rule_and_series_has_a_plain_name() -> None:
    for name in rulebook.names():
        assert not set("._") & set(titles.of_rule(name)), name
    named = [titles.of_series(n) for n in [*series(), "in.repo_rate"]]
    assert not [t for t in named if "_" in t or t.count(".") > 0]
    assert len(set(named)) == len(named)
    assert titles.of_rule("levy.new_thing") == "Levy, new thing", "one that nobody named yet"


# Series


def test_a_series_is_found_by_plain_words(do, data) -> None:  # noqa: F811
    for month in range(1, 12):
        data.point("in.cpi_yoy", date(2026, month, 28), month, known_on=date(2026, month + 1, 12))
    for month in range(1, 12):
        data.point("in.cpi_yoy", date(2025, month, 28), month, known_on=date(2025, month + 1, 12))
    made = do("data.series", {"name": "Inflation consumer prices", "years": 5})["payload"]
    assert made["headline"].startswith("Inflation in India, consumer prices: 11")
    assert len(_table({"payload": made}, "Every value, newest first")) == 22
    several = do("data.series", {"name": "inflation"})["payload"]
    assert "2 series fit “inflation”" in several["headline"]
    assert {r[0] for r in several["tables"][0]["rows"]} == {"in.cpi_yoy", "in.food_cpi_yoy"}
    none = do("data.series", {"name": "number of tigers"})
    assert none["payload"] is None and "Leave the box empty" in none["reason"]


# Prices


def test_every_day_is_shown(do, data) -> None:  # noqa: F811
    made = do("data.prices", {"symbol": "INFY"})
    assert len(_table(made, DAYS)) == len(made["payload"]["data"]["rows"]) > 100


def test_a_missing_newest_day_is_explained(db, founder) -> None:
    held = FakeData(today=TODAY)
    days = [d for d in weekdays(TODAY - timedelta(60), 60) if d < TODAY - timedelta(5)]
    held.share("INFY", start=days[0], days=len(days))
    made = run_capability(db, founder, "data.prices", {"symbol": "INFY"}, data=held)
    notes = " ".join(made["result"]["payload"]["notes"])
    assert "There is no price yet for" in notes
    past = {"symbol": "INFY", "end": str(days[-1])}
    made = run_capability(db, founder, "data.prices", past, data=held)
    assert "no price yet" not in " ".join(made["result"]["payload"]["notes"])


def test_a_name_in_place_of_a_symbol_is_pointed_to_the_symbol(do, data) -> None:  # noqa: F811
    data.share("HDFCBANK", start=START, days=50, name="HDFC Bank")
    found = do("data.prices", {"symbol": "HDFC"})
    assert found["payload"] is None
    assert "Perhaps you mean HDFCBANK (HDFC Bank)" in found["reason"]
    assert "Find an instrument" in do("data.prices", {"symbol": "NOSUCH"})["reason"]


# Health


def test_a_row_for_a_holiday_does_not_spoil_a_good_share(do, data) -> None:  # noqa: F811
    rows = list(data.bars("INFY", START, adjusted=False).rows)
    shut = rows[40].day
    data.holiday(shut)
    rows[40] = rows[39].model_copy(update={"day": shut, "volume": 0})
    data.bars_of("INFY", rows)
    found = do("data.health", {"symbols": ["INFY"], "years": 1})["payload"]
    assert found["data"]["verdicts"] == {"INFY": "good"}
    assert f"{shut:%d %b %Y}, when the exchange was closed" in " ".join(found["notes"])


def test_one_day_without_a_trade_is_a_hint_and_many_are_not(data) -> None:  # noqa: F811
    rows = list(data.bars("INFY", START, adjusted=False).rows)
    days = [r.day for r in rows]

    def verdict(quiet: int) -> str:
        some = [r.model_copy(update={"volume": 0}) if n < quiet else r for n, r in enumerate(rows)]
        return quality.judge(some, days, share=True).verdict

    assert [verdict(n) for n in (0, 1, 5, 40)] == ["good", "good", "look", "do not use"]


def test_a_gap_in_the_calendar_is_still_a_gap(do, data, monkeypatch) -> None:  # noqa: F811
    def unknown(*_, **__):
        raise DataGap("no_holiday_list", "the holidays are not known")

    monkeypatch.setattr(data, "trading_days", unknown)
    found = do("data.rule", {"question": "Is 26 January 2026 a trading holiday?"})
    assert found["payload"] is None and "not known" in found["reason"]
