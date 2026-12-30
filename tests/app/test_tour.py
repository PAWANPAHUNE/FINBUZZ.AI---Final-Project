"""The figures of the relief: every height comes from a saved answer and the prices behind it."""

from __future__ import annotations

import json
from collections import Counter
from datetime import timedelta
from pathlib import Path

import psycopg
import pytest

from finbuzz.core.db import Database
from finbuzz.data.found import Found, PriceRow
from finbuzz.data.keep import keep
from finbuzz.services import registry
from finbuzz.services.market.common import INDICES
from finbuzz.web import tour

from .fake_data import ALL_RIGHTS, FakeData
from .market_data import run_on_last_day
from .test_pages_work import user_of
from .test_sectors import seven_sectors

RELIEF = "/api/tour/relief"
SOURCE_TREE = Path(tour.__file__).parents[1]
ROOT = SOURCE_TREE.parents[1]
WANTS = ROOT / "frontend/src/tour/wants.json"
SOURCE = "yahoo"


@pytest.fixture
def prices(owner: psycopg.Connection) -> FakeData:
    owner.execute("TRUNCATE market.prices")
    fake = seven_sectors()
    # The saved answer names the source that the prices are kept under.
    named = fake.ref
    fake.ref = lambda dataset: named(dataset).model_copy(update={"provider": SOURCE})  # type: ignore[method-assign]
    assert fake.rights == ALL_RIGHTS
    return fake


def put(owner: psycopg.Connection, fake: FakeData) -> None:
    rows = [
        PriceRow(market="IN", symbol=symbol, bar=bar)
        for (market, symbol), bars in fake._rows.items() if market == "IN" and symbol in INDICES
        for bar in bars
    ]  # fmt: skip
    keep(owner, SOURCE, Found(prices=rows))


def rotated(db: Database, owner: psycopg.Connection, fake: FakeData, **given) -> dict:
    run = run_on_last_day(
        db, user_of(owner, "asha@example.com"), "sectors.rotation",
        {"index": "NIFTY50", **given}, data=fake,
    )  # fmt: skip
    assert run["result"]["payload"], run["reason"]
    return run


def test_before_anything_was_worked_out_there_is_no_relief(asha) -> None:
    said = asha.get(RELIEF).json()
    assert (said["status"], said["sectors"], said["weeks"]) == ("none", [], [])
    assert "not been worked out yet" in said["reason"]


def test_the_newest_week_is_exactly_what_the_saved_answer_says(asha, db, owner, prices) -> None:
    run = rotated(db, owner, prices)
    put(owner, prices)
    said = asha.get(RELIEF).json()
    saved = run["result"]["payload"]["data"]
    assert said["run"] == str(run["id"])
    assert said["day"] == saved["day"] == said["weeks"][-1]
    assert [s["symbol"] for s in said["sectors"]] == saved["order"]
    assert {s["symbol"]: s["ahead"][-1] for s in said["sectors"]} == saved["ahead"]
    assert len(said["weeks"]) == tour.WEEKS
    assert all(len(s["ahead"]) == tour.WEEKS for s in said["sectors"])


def test_an_earlier_week_is_worked_out_by_hand(asha, db, owner, prices) -> None:
    rotated(db, owner, prices)
    put(owner, prices)
    said = asha.get(RELIEF).json()
    back = 4
    held = {n: [b.close for b in prices._rows["IN", n]] for n in ("NIFTYBANK", "NIFTY50")}
    last = -1 - 5 * back
    bank, main = (100 * (c[last] / c[last - 63] - 1) for c in held.values())
    [found] = [s for s in said["sectors"] if s["symbol"] == "NIFTYBANK"]
    assert found["ahead"][-1 - back] == round(bank - main, 2)
    assert said["weeks"][-1 - back] == str(prices._rows["IN", "NIFTY50"][last].day)


def test_a_week_without_a_price_stays_open(asha, db, owner, prices) -> None:
    del prices._rows["IN", "NIFTYIT"][-1 - 5 * 3]
    rotated(db, owner, prices)
    put(owner, prices)
    [it] = [s for s in asha.get(RELIEF).json()["sectors"] if s["symbol"] == "NIFTYIT"]
    assert it["ahead"][-4] is None
    assert it["ahead"][-5] is not None and it["ahead"][-1] is not None


def test_prices_that_changed_since_give_no_relief(asha, db, owner, prices) -> None:
    rotated(db, owner, prices)
    rows = prices._rows["IN", "NIFTYBANK"]
    rows[-64] = rows[-64].model_copy(update={"low": 1.0, "close": rows[-64].close * 0.9})
    put(owner, prices)
    said = asha.get(RELIEF).json()
    assert (said["status"], said["sectors"]) == ("none", [])
    assert "changed its prices" in said["reason"]


def test_prices_that_are_not_kept_give_no_relief(asha, db, owner, prices) -> None:
    rotated(db, owner, prices)
    said = asha.get(RELIEF).json()
    assert (said["status"], said["sectors"]) == ("none", [])
    assert "prices" in said["reason"]


def test_a_newer_day_counts_before_a_newer_run(asha, db, owner, prices) -> None:
    newest = rotated(db, owner, prices)
    rotated(db, owner, prices, on=str(prices.today - timedelta(30)))
    put(owner, prices)
    assert asha.get(RELIEF).json()["run"] == str(newest["id"])


def test_an_old_reading_says_so(asha, db, owner, prices) -> None:
    rotated(db, owner, prices)
    put(owner, prices)
    # The made-up market ended in 2024.
    assert asha.get(RELIEF).json()["status"] == "stale"


def test_nobody_sees_the_reading_of_another(asha, ravi, client, db, owner, prices) -> None:
    rotated(db, owner, prices)
    put(owner, prices)
    assert ravi.get(RELIEF).json()["status"] == "none"
    assert client.get(RELIEF).status_code == 401


# ---------- The guide ----------


def test_the_guide_gives_every_feature_in_order(asha, client) -> None:
    said = asha.get("/api/tour").json()["features"]
    assert [f["key"] for f in said] == [f.key for f in tour.features()]
    assert len(said) >= 16
    assert client.get("/api/tour").status_code == 401


def test_a_feature_names_its_services_as_they_are_in_this_build(asha) -> None:
    [size] = [f for f in asha.get("/api/tour").json()["features"] if f["key"] == "size"]
    held = registry.get("risk.position_size")
    assert held is not None
    [found] = [s for s in size["services"] if s["id"] == held.id]
    assert found == {"id": held.id, "there": True, "title": held.title, "does": held.does,
                     "slow": held.slow, "writes": held.writes}  # fmt: skip


def test_every_service_of_the_guide_is_here() -> None:
    named = {s for f in tour.features() for s in [*f.services, f.example]}
    assert not [s for s in named if registry.get(s) is None]


def test_the_example_belongs_to_the_feature_and_can_be_filled_in(asha) -> None:
    for feature in tour.features():
        assert feature.example in feature.services
        form = asha.get(f"/api/forms/{feature.example}?example=true").json()
        assert form["title"], feature.key


def test_the_texts_are_short_and_complete() -> None:
    for f in tour.features():
        texts = [
            f.promise,
            *f.give,
            *f.get,
            *f.how,
            *f.also,
            *f.limits,
            *(b.why for b in f.built_with),
        ]
        for text in texts:
            assert len(text.split()) <= 20, (f.key, text)
        assert 3 <= len(f.how) <= 5, f.key
        assert 2 <= len(f.also) <= 4, f.key
        assert f.give and f.get and f.limits and f.built_with, f.key


def test_what_has_to_be_there_first_is_a_service_that_makes_it(asha) -> None:
    said = {f["key"]: f["first"] for f in asha.get("/api/tour").json()["features"]}
    assert said["size"] is None
    assert said["practice"]["id"] == "practice.open"
    assert all(first["there"] and first["writes"] for first in said.values() if first)


def test_every_want_leads_to_a_service_that_is_here() -> None:
    moments = json.loads(WANTS.read_text(encoding="utf-8"))
    named = [s for m in moments for w in m["wants"] for s in w["services"]]
    assert not [s for s, times in Counter(named).items() if times > 1]
    assert not [s for s in named if registry.get(s) is None]


def test_what_a_feature_is_built_with_is_used_by_its_services() -> None:
    """Every name under `built_with` says where in the code it is, and there it is."""
    for f in tour.features():
        for part in f.built_with:
            for place in part.where:
                path, _, word = place.partition(":")
                file = (ROOT if path.startswith("frontend/") else SOURCE_TREE) / path
                assert file.exists(), (f.key, part.name, place)
                assert word in file.read_text(), (f.key, part.name, place)


def test_without_its_file_the_guide_says_so(asha, monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(tour, "TEXTS", tmp_path / "nothing.yaml")
    tour.features.cache_clear()
    try:
        reply = asha.get("/api/tour")
        assert reply.status_code == 503
        assert "guide" in reply.json()["detail"]
    finally:
        tour.features.cache_clear()
