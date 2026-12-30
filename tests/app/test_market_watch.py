"""A planted change in a source, a model, a score or a kind of trade is noticed on its day."""

from __future__ import annotations

from datetime import datetime, time
from uuid import uuid4

import pytest
from psycopg.types.json import Jsonb

from finbuzz.core.db import Database
from finbuzz.data.contracts import Bars
from finbuzz.data.order import INDIA
from finbuzz.finance import watch

from .fake_data import LOCAL_ONLY, FakeData, weekdays
from .market_data import START, index_prices, small_market
from .market_data import run_on_last_day as run_capability
from .test_news import answer

ONE = {"symbols": ["IT0"]}


def test_usual_by_hand() -> None:
    held = watch.usual([10, 11, 9, 10, 12, 8, 10, 11, 9], 0)
    assert (held.middle, round(held.room, 3)) == (10, 7.413)
    assert held.is_odd(17.5) and not held.is_odd(17.4)
    assert watch.usual([1] * 7, 0) is None
    # A very steady past makes no trifle odd, and one wild day does not widen the room.
    assert not watch.usual([1.0] * 20, 0.5).is_odd(1.4)
    assert watch.usual([1.0] * 19 + [500.0], 0.5).is_odd(2)


def test_fewer_winners_by_hand() -> None:
    # 20 won of 20 before, 0 of 10 lately: one way in 30 over 10.
    assert watch.fewer_wins([True] * 20, [False] * 10) == pytest.approx(1 / 30045015)
    assert watch.fewer_wins([True, False] * 10, [True, False] * 5) > 0.3
    assert watch.fewer_wins([True] * 19, [False] * 10) is None


def second(fake: FakeData, name: str, last: float = 1.0, cut: int = 0) -> None:
    """Another source that agrees within some paise, until its last day."""
    held = fake.bars(name, START, fake.today, adjusted=False)
    rows = [r.model_copy(update={"close": round(r.close * 1.0002, 2)}) for r in held.rows]
    if last != 1.0:
        rows[-1] = rows[-1].model_copy(update={"close": rows[-1].close * last,
                                               "high": rows[-1].high * max(last, 1),
                                               "low": rows[-1].low * min(last, 1)})  # fmt: skip
    kept = rows[: len(rows) - cut]
    fake.second[name] = Bars(**{**held.__dict__, "rows": tuple(kept)})


def test_quiet_sources_give_nothing(db: Database, founder) -> None:
    fake = small_market()
    second(fake, "IT0")
    held = answer(run_capability(db, founder, "market.drift_watch", ONE, data=fake))
    assert held["data"]["count"] == 0 and "Nothing behaves differently" in held["headline"]


def test_a_source_that_starts_to_disagree(db: Database, founder) -> None:
    fake = small_market()
    second(fake, "IT0", last=1.02)
    held = answer(run_capability(db, founder, "market.drift_watch", ONE, data=fake))
    assert [o["what"] for o in held["data"]["odd"]] == ["IT0: second against synthetic"]


def test_a_source_that_falls_silent(db: Database, founder) -> None:
    fake = small_market()
    second(fake, "IT0", cut=6)
    held = answer(run_capability(db, founder, "market.drift_watch", ONE, data=fake))
    assert held["data"]["silent"][0]["what"] == "IT0 from second"
    assert held["data"]["silent"][0]["last_day"] == str(weekdays(START, 420)[-7])


def test_volume_in_another_unit_is_noticed_and_a_split_is_not(db: Database, founder) -> None:
    fake = small_market()
    rows = list(fake._rows["IN", "IT0"])
    fake.bars_of("IT0", [*rows[:-1], rows[-1].model_copy(update={"volume": rows[-1].volume / 1e5})])
    held = answer(run_capability(db, founder, "market.drift_watch", ONE, data=fake))
    assert [o["what"] for o in held["data"]["odd"]] == ["IT0: size of its volume from synthetic"]
    fine = small_market()
    fine.split("IT0", weekdays(START, 420)[-1], 5)
    held = answer(run_capability(db, founder, "market.drift_watch", ONE, data=fine))
    assert held["data"]["odd"] == []


def test_a_model_that_answers_at_a_different_length(db: Database, founder) -> None:
    fake = small_market()
    days = weekdays(START, 420)[-12:]
    with db.space(founder.tenant_id) as conn:
        run_id = conn.execute(
            "INSERT INTO runs (tenant_id, user_id, kind, title, privacy, status) "
            "VALUES (%s, %s, 'ask', 'x', 'public', 'done') RETURNING id",
            (founder.tenant_id, founder.id),
        ).fetchone()["id"]
        for n, day in enumerate(days):
            for call in range(4):
                tokens = 200 + call * 5 if n < 11 else 2000
                conn.execute(
                    "INSERT INTO run_steps (tenant_id, run_id, key, kind, name, at, ms, "
                    "output_tokens) VALUES (%s, %s, %s, 'model', 'model-a', %s, 900, %s)",
                    (founder.tenant_id, run_id, str(uuid4()),
                     datetime.combine(day, time(10), INDIA), tokens),
                )  # fmt: skip
    held = answer(run_capability(db, founder, "market.drift_watch", ONE, data=fake))
    assert [o["what"] for o in held["data"]["odd"]] == ["model-a: length of an answer"]
    earlier = answer(run_capability(db, founder, "market.drift_watch",
                                    {**ONE, "on": str(days[-2])}, data=fake))  # fmt: skip
    assert earlier["data"]["count"] == 0


def test_a_score_that_jumps(db: Database, founder) -> None:
    fake = small_market()
    days = weekdays(START, 420)[-12:]
    with db.space(founder.tenant_id) as conn:
        for n, day in enumerate(days):
            result = {
                "payload": {
                    "data": {"day": str(day), "scores": {"breadth": 60 + n % 3 if n < 11 else 5}}
                }
            }
            conn.execute(
                "INSERT INTO runs (tenant_id, user_id, kind, ref, title, privacy, status, result, "
                "finished_at) VALUES (%s, %s, 'service', 'market.regime_daily', 'x', 'personal', "
                "'done', %s, now())",
                (founder.tenant_id, founder.id, Jsonb(result)),
            )
    held = answer(run_capability(db, founder, "market.drift_watch", ONE, data=fake))
    assert [o["what"] for o in held["data"]["odd"]] == ["Breadth: change in a day"]


def test_what_was_worked_out_from_closed_data_stays_closed(db: Database, founder) -> None:
    fake = small_market()
    days = weekdays(START, 420)[-12:]
    closed = FakeData(rights=LOCAL_ONLY).ref("closed").model_dump(mode="json")
    with db.space(founder.tenant_id) as conn:
        for n, day in enumerate(days):
            data = {"day": str(day), "scores": {"breadth": 60 + n % 3}}
            result = {"sources": [closed], "payload": {"data": data}}
            conn.execute(
                "INSERT INTO runs (tenant_id, user_id, kind, ref, title, privacy, status, result, "
                "finished_at) VALUES (%s, %s, 'service', 'market.regime_daily', 'x', 'personal', "
                "'done', %s, now())",
                (founder.tenant_id, founder.id, Jsonb(result)),
            )
    run = run_capability(db, founder, "market.drift_watch", ONE, data=fake)
    assert not all(s["rights"]["ai_process"] for s in run["result"]["sources"])


def test_with_nothing_named_the_index_and_your_own_shares_are_compared(db, founder) -> None:
    fake = small_market()
    index_prices(fake, "NIFTY50", 420, 3)
    held = answer(run_capability(db, founder, "market.drift_watch", {}, data=fake))
    # No share is put in the person's mouth: only the index, until they have an idea of their own.
    assert "Prices compared for: Nifty 50." in held["notes"]
    idea = {"symbol": "IT0", "statement": "Should rise", "kind": "breakout"}
    run_capability(db, founder, "journal.new_idea", idea, data=fake)
    held = answer(run_capability(db, founder, "market.drift_watch", {}, data=fake))
    assert "Prices compared for: Nifty 50, IT0." in held["notes"]
