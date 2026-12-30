"""The ready-made workflows of market, news and the economy, from start to finish."""

from __future__ import annotations

from finbuzz.harness import runs
from finbuzz.harness.engine import advance
from finbuzz.workflows import engine
from finbuzz.workflows.library import ready

from .fakes import Fake
from .market_data import START, small_market
from .service_help import run_capability
from .test_macro_board import economy
from .test_market_briefs import DAYS, SHORT, weekdays, world
from .test_news import answer, jumped

MINE = ("market-regime-daily", "news-results-season", "macro-week")


def go(db, user, name: str, given: dict, data) -> dict:
    run_id = engine.start(db, user, ready()[name], given)
    models = {"groq": Fake("no"), "claude": Fake("no")}
    advance(db, user.tenant_id, run_id, models, lambda run: engine.carry(run, data))
    run = runs.read(db, user, run_id)
    assert run["status"] == "done", run["reason"]
    return {p["step"]: p for p in run["result"]["payload"]["parts"]} | {
        "left_out": run["result"]["payload"]["left_out"]
    }


def test_each_is_there_and_fits_the_capabilities() -> None:
    for name in MINE:
        assert ready()[name].check() == []
        ready()[name].read_inputs(ready()[name].example)


def test_the_daily_check_says_what_its_steps_say(db, founder) -> None:
    fake, day = world(), str(weekdays(START, DAYS)[-1])
    parts = go(db, founder, "market-regime-daily", {**SHORT, "on": day}, fake)
    alone = answer(
        run_capability(db, founder, "market.regime_daily", {**SHORT, "on": day}, data=fake)
    )
    assert parts["limit"]["data"]["state"] == alone["data"]["state"]
    assert parts["limit"]["data"]["scores"]["breadth"] == parts["breadth"]["data"]["score"]
    # The made-up economy lacks most series, so this step is left out and named.
    assert "economy" in parts or any("economy" in line for line in parts["left_out"])


def test_the_week_of_the_economy_goes_on_without_the_board(db, founder) -> None:
    whole = go(db, founder, "macro-week", {}, economy())
    assert {"coming", "board"} <= set(whole)
    without = go(db, founder, "macro-week", {"country": "US"}, economy())
    assert "coming" in without and any("board" in line for line in without["left_out"])


def test_the_results_season_reads_the_shares_it_is_given(db, founder) -> None:
    fake = small_market()
    fake.event("results", jumped(fake, "IT0", 3, 8, []), "Results", "IT0")
    parts = go(db, founder, "news-results-season",
               {"symbols": ["IT0"], "on": str(fake.today)}, fake)  # fmt: skip
    assert [s["symbol"] for s in parts["reactions"]["data"]["shares"]] == ["IT0"]
    assert set(parts) - {"left_out"} | {line.split(":")[0] for line in parts["left_out"]} == {
        "coming",
        "reactions",
        "drift",
    }


def test_the_headline_of_the_daily_check_is_its_verdict_and_not_the_economy():
    """The last step that is shown would speak otherwise."""
    assert ready()["market-regime-daily"].headline == "limit"
