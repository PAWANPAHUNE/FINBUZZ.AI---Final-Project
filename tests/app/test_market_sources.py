"""A source that does not work at the moment is named as the reason, not called a missing price."""

from __future__ import annotations

from datetime import date

import pytest

from finbuzz.data.contracts import DataGap

from .fake_data import FakeData, weekdays
from .market_data import START, names, small_market
from .service_help import run_capability
from .test_market_briefs import DAYS, SHORT, world
from .test_news import answer

RESTS = "Yahoo Finance: it rests after a problem"


class Resting(FakeData):
    """Prices whose source does not answer for some names, when many days are asked for."""

    silent: frozenset[str] = frozenset()
    shortest = 0

    def bars(self, symbol: str, start: date, end: date | None = None, **more):
        if symbol in self.silent and ((end or self.today) - start).days > self.shortest:
            raise DataGap("resting", f"there are no prices of {symbol}: {RESTS}", "provider_error")
        return super().bars(symbol, start, end, **more)


def market(silent: list[str], shortest: int = 0) -> Resting:
    fake = small_market(data=Resting(today=weekdays(START, 420)[-1]))
    assert isinstance(fake, Resting)
    fake.silent, fake.shortest = frozenset(silent), shortest
    return fake


@pytest.mark.parametrize("name", ["market.falls", "market.breadth", "market.breakouts"])
def test_shares_without_an_answer_name_the_source(db, founder, name) -> None:
    given = {"index": "NIFTY50"}
    run = run_capability(db, founder, name, given, data=market(names()[:5]))
    held = run["result"]
    assert held["reason_code"] == "too_few_members" and held["status"] == "provider_error"
    assert RESTS in run["reason"]


@pytest.mark.parametrize("name", ["market.bubble", "market.top_risk", "sectors.rotation"])
def test_an_index_without_an_answer_names_the_source(db, founder, name) -> None:
    # The last days are here, so that the day is known, and the years before are not.
    fake = market(["NIFTY50", "NIFTYBANK"], shortest=60)
    run = run_capability(db, founder, name, {"index": "NIFTY50"}, data=fake)
    assert run["result"]["status"] == "provider_error"
    assert RESTS in run["reason"] and "NIFTY50" not in run["reason"]


def test_an_old_price_is_still_called_an_old_price(db, founder) -> None:
    fake, day = small_market(), weekdays(START, 420)[-1]
    fake.bars_of("NIFTY50", [r for r in fake._rows["IN", "NIFTY50"] if r.day < day])
    run = run_capability(db, founder, "market.bubble", {"on": str(day)}, data=fake)
    assert run["result"]["reason_code"] == "old_prices"


def test_a_score_that_cannot_be_worked_out_has_its_reason(db, founder) -> None:
    fake = world()  # five of the eleven sectors have members
    given = {**SHORT, "on": str(weekdays(START, DAYS)[-1])}
    held = answer(run_capability(db, founder, "market.regime_daily", given, data=fake))
    scores = next(t for t in held["tables"] if t["title"].startswith("Scores"))
    gaps = next(t for t in held["tables"] if t["title"] == "Not there, or old")
    row = next(r for r in scores["rows"] if r[0] == "Health of the sectors")
    why = [r[1] for r in gaps["rows"] if r[0] == "Health of the sectors"]
    assert row[2] is None
    assert len(why) == 1 and "Nifty Auto" in why[0] and "all 11" in why[0]
