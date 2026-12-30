"""From a question to the answer, through the real queue, the real tables and a made-up internet."""

# ruff: noqa: F811
from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest

from finbuzz.data.contracts import DataGap
from finbuzz.data.engine import Engine, open_data

from .data_help import YAHOO, _days_until, fetching, market, web, yahoo_chart  # noqa: F401

YESTERDAY = date.today() - timedelta(1)
LAST = _days_until(YESTERDAY, 1)[0]
START = LAST - timedelta(60)


@pytest.fixture
def engine(db) -> Engine:
    return Engine(db, wait=8)


def test_prices_come_through_the_fetch_program_and_are_asked_for_once(
    settings, market, web, engine
) -> None:
    web.on(YAHOO + "M&M.NS", yahoo_chart([100.0 + n for n in range(60)]))
    with fetching(settings, web):
        first = engine.bars("m&m", START)
        again = engine.bars("M&M", START)

    assert first.last.close == 159 and first.last.day == LAST and first.adjusted
    assert (first.source.provider, first.source.rights.ai_process) == ("yahoo", False)
    assert first.source.hash and first.notes == ()
    assert again.rows == first.rows and len(web.asked) == 1


def test_a_split_is_corrected_only_for_a_reader_who_knew_it(settings, market, web, engine) -> None:
    split = _days_until(YESTERDAY, 10)[0]
    web.on(YAHOO + "INFY.NS", yahoo_chart([50.0] * 40, splits={split: (2, 1)}, dividends={LAST: 3}))
    with fetching(settings, web):
        now = engine.bars("INFY", START)
        raw = engine.bars("INFY", START, adjusted=False)
        then = engine.bars("INFY", START, known_on=split - timedelta(1))
        acts = engine.actions("INFY")

    assert {r.close for r in now.rows} == {50}
    assert (raw.rows[0].close, raw.last.close) == (100, 50)
    assert {r.close for r in then.rows} == {100} and then.last.day < split
    assert [(a.kind, a.value) for a in acts] == [("split", 2), ("dividend", 3)]


def test_when_the_first_source_fails_the_next_one_answers_by_name(
    settings, market, web, engine
) -> None:
    """The archive of saved files stands in for the source that is off."""
    days = _days_until(YESTERDAY, 40)
    for day in days:
        market.execute(
            "INSERT INTO market.prices (source, market, symbol, day, open, high, low, close, "
            "volume) VALUES ('nse_files', 'IN', 'INFY', %s, 70, 71, 69, 70, 5)",
            (day,),
        )
    web.on(YAHOO, 403)
    with fetching(settings, web):
        found = engine.bars("INFY", days[0])

    assert found.source.provider == "nse_files" and found.last.close == 70
    assert "Yahoo" in found.notes[0] and "refused" in found.notes[0]
    state = market.execute(
        "SELECT rests_until > now() + interval '5 hours' FROM market.source_state "
        "WHERE source = 'yahoo'"
    ).fetchone()
    assert state == (True,)


def test_no_source_is_a_gap_that_says_what_each_one_answered(settings, market, web, engine) -> None:
    with fetching(settings, web), pytest.raises(DataGap) as gap:
        engine.bars("NOSUCH", START)
    assert gap.value.reason_code == "not_found" and gap.value.status == "missing"
    assert "Yahoo" in gap.value.reason and "UPSTOX_ANALYTICS_TOKEN" in gap.value.reason


def test_without_the_fetch_program_nothing_waits(market, engine) -> None:
    before = datetime.now()
    with pytest.raises(DataGap, match="the fetch program is not running"):
        engine.bars("INFY", START)
    assert datetime.now() - before < timedelta(seconds=2)


def test_one_bad_symbol_does_not_stop_the_others(settings, market, web, engine) -> None:
    web.on(YAHOO + "INFY.NS", yahoo_chart([10.0] * 50))
    with fetching(settings, web):
        found, gaps = engine.many_bars(["INFY", "GONE", "not a symbol!"], START)
    assert list(found) == ["INFY"] and set(gaps) == {"GONE", "not a symbol!"}


def test_a_corrected_price_is_not_shown_to_a_reader_of_the_past(
    settings, market, web, engine
) -> None:
    web.on(YAHOO + "INFY.NS", yahoo_chart([10.0] * 50))
    with fetching(settings, web):
        engine.bars("INFY", START)
    # The first version came ten days ago, and today the source says something else.
    market.execute("UPDATE market.prices SET received_at = now() - interval '10 days'")
    market.execute("UPDATE market.requests SET done_at = now() - interval '9 days'")
    web.on(YAHOO + "INFY.NS", yahoo_chart([10.0] * 49 + [12.0]))
    with fetching(settings, web):
        now = engine.bars("INFY", START)
        then = engine.bars("INFY", START, LAST, known_on=date.today() - timedelta(1))
    assert now.last.close == 12
    assert then.last.day == LAST and then.last.close == 10


def test_the_users_switch_lets_a_source_go_to_a_model(settings, market, web, db, founder) -> None:
    market.execute(
        "INSERT INTO settings (tenant_id, name, value) VALUES (%s, 'ai_process:yahoo', 'true')",
        (founder.tenant_id,),
    )
    web.on(YAHOO + "INFY.NS", yahoo_chart([10.0] * 50))
    with fetching(settings, web):
        mine = open_data(db, founder.tenant_id).bars("INFY", START)
        other = Engine(db, wait=8).bars("INFY", START)
    assert mine.source.rights.ai_process and "your-choice" in mine.source.licence_id
    assert not other.source.rights.ai_process


def test_a_name_is_known_from_a_list_or_from_an_answer_of_before(
    settings, market, web, engine
) -> None:
    """The real question to the database: with names, and with none that is left."""
    web.on(YAHOO + "INFY.NS", yahoo_chart([50.0] * 40))
    with fetching(settings, web):
        engine.bars("INFY", START)

    assert engine.known(["INFY", "NOBODY"]) == {"INFY"}
    assert engine.known(["NOBODY"]) == set()
    assert engine.known([]) == set()
