# ruff: noqa: F401, F811
"""Prices that may miss a split, prices at zero, and dates that do not hold every day."""

from __future__ import annotations

from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from finbuzz.data.contracts import Bar
from finbuzz.services import saving
from finbuzz.services.risk import breaker, losses
from finbuzz.services.theses import store

from .fake_data import FakeData
from .service_help import run_capability
from .test_risk_gate import covered, key, not_corrected
from .test_risk_words import WED, at

HELD = [{"symbol": s, "quantity": 10, "average_cost": 100} for s in ("AAA", "BBB")]


def shares() -> FakeData:
    fake = FakeData()
    for n, symbol in enumerate(("AAA", "BBB", "NIFTY50")):
        fake.share(symbol, start=date.today() - timedelta(400), days=287, wiggle=0.02, seed=n)
    return fake


@pytest.fixture
def do(db, founder):
    def run(name: str, data, **given) -> dict:
        made = run_capability(db, founder, f"risk.{name}", given, data=data)
        return made["result"] | {"reason": made["reason"]}

    return run


ONE_SHARE = {
    "drawdown": {"symbol": "AAA"},
    "position_size": {"symbol": "AAA", "method": "atr", "account": 100000, "entry": 100},
    "volatility_size": {"symbol": "AAA", "account": 100000},
}


def zero(fake: FakeData, symbol: str) -> FakeData:
    rows = fake._rows["IN", symbol]
    bad = Bar.model_construct(**(rows[-30].model_dump() | {"close": 0.0, "low": 0.0}))
    fake._rows["IN", symbol] = [*rows[:-30], bad, *rows[-29:]]
    return fake


@pytest.mark.parametrize(("spoil", "says"), [(not_corrected, "may miss a split"),
                                             (zero, "no real price of AAA")])  # fmt: skip
def test_no_figure_comes_from_prices_that_cannot_be_used(do, spoil, says) -> None:
    for name, given in ONE_SHARE.items():
        assert do(name, shares(), **given)["payload"], name
        made = do(name, spoil(shares(), "AAA"), **given)
        assert made["payload"] is None and says in made["reason"], name
    made = do("moves", spoil(shares(), "AAA"), holdings=HELD)
    missing = made["payload"]["data"]["missing"]
    assert made["status"] == "partial" and says in missing["AAA"] and "BBB" not in missing
    made = do("crisis_replay", spoil(shares(), "AAA"), holdings=HELD, crisis="own",
              start=str(date.today() - timedelta(90)), end=str(date.today()))  # fmt: skip
    [replay] = made["payload"]["data"]["replays"]
    assert made["status"] == "partial" and replay["changes"]["AAA"][1] == "index NIFTY50"


def test_the_volume_of_days_before_a_split_does_not_count(do) -> None:
    made = do("days_to_exit", not_corrected(shares(), "AAA"), holdings=[
        {"symbol": s, "quantity": 10} for s in ("AAA", "BBB")])  # fmt: skip
    assert made["status"] == "partial"
    assert list(made["payload"]["data"]["missing"]) == ["AAA"]


def test_days_without_a_list_are_said_beside_the_events(do) -> None:
    today = saving.local_day("IN")
    said = "No list of company dates is saved for 3 days."
    fake = shares()
    fake.event("results", today + timedelta(2), "Results", "AAA")
    made = do("events", covered(fake), symbols=["AAA"])
    assert made["status"] == "ok" and made["payload"]["data"]["unsure"] == []
    for symbol in ("AAA", "BBB"):
        made = do("events", covered(shares_with_event(today), notes=(said,)), symbols=[symbol])
        assert made["status"] == "partial" and said in made["payload"]["notes"]
        assert "does not hold every day" in made["payload"]["headline"]


def shares_with_event(today: date) -> FakeData:
    fake = shares()
    fake.event("results", today + timedelta(2), "Results", "AAA")
    return fake


# A typed price and the prices before it


def bad(row: Bar) -> Bar:
    return Bar.model_construct(**(row.model_dump() | dict.fromkeys(("low", "close"), 0.0)))


def risen(spoil) -> FakeData:
    """Bought at 100 in January, 150 at the end of February and in March until `spoil`."""
    fake = FakeData(today=WED)
    fake.share("UPCO", start=date(2026, 1, 1), closes=[100] * 20 + [150] * 30)
    rows = [r for r in fake._rows["IN", "UPCO"] if r.day <= WED]
    fake._rows["IN", "UPCO"] = spoil(rows)
    return fake


@pytest.mark.parametrize(
    ("spoil", "loss"),
    [
        (lambda rows: [*rows[:-1], bad(rows[-1])], 290),
        # Nothing says what it was worth when the week began.
        (lambda rows: rows[:-6], None),
        (lambda rows: rows[:-1], 290),
    ],
    ids=["the newest is zero", "a week old", "of yesterday"],
)
def test_a_typed_price_is_compared_with_the_real_closes_before_it(
    db, founder, at, spoil, loss
) -> None:
    ctx_data, begin = risen(spoil), breaker.starts(WED, WED)
    with db.space(founder.tenant_id) as conn:
        row = store.create(conn, store.Idea(symbol="UPCO", statement="x"), key(), WED)
        bought = store.Deal(quantity=10, price=100, day=date(2026, 1, 5))
        store.open_position(conn, row["id"], key(), bought, WED)
        book = losses.load(conn, "IN", date(2026, 2, 20))

    def look(now: float) -> losses.Measured:
        ctx = SimpleNamespace(data=ctx_data)
        return losses.measure(ctx, "IN", book.now(), begin, WED, WED, {"UPCO": now}, 20)

    made = look(121)
    assert made.loss("month") == (loss and pytest.approx(loss)), made
    assert made.at_least("month") == pytest.approx(290)
    # The price is typed far from the last real close, whatever was paid.
    assert look(100).slips and look(100).loss("month") is None


def test_a_bad_price_at_the_start_of_a_period_is_not_replaced_by_an_older_one(
    db, founder, at
) -> None:
    def spoil(rows):
        return [bad(r) if r.day == date(2026, 2, 27) else r for r in rows]

    with db.space(founder.tenant_id) as conn:
        row = store.create(conn, store.Idea(symbol="UPCO", statement="x"), key(), WED)
        bought = store.Deal(quantity=10, price=100, day=date(2026, 1, 5))
        store.open_position(conn, row["id"], key(), bought, WED)
        book = losses.load(conn, "IN", date(2026, 2, 20))
    ctx, begin = SimpleNamespace(data=risen(spoil)), breaker.starts(WED, WED)
    made = losses.measure(ctx, "IN", book.now(), begin, WED, WED)
    assert made.loss("month") is None and "before one of the periods" in made.unsure[0]


def test_a_demerger_is_no_loss_from_the_first_day_on() -> None:
    """Bought at 1000. The company gave a part away, 1000 became 625, and old prices are corrected
    for it. The days before it count as they were, on the share count of the trade."""
    day = date(2026, 2, 10)
    rows = tuple(Bar(day=d, open=p, high=p, low=p, close=p, volume=1) for d, p in (
        (date(2026, 2, 6), 625.0), (date(2026, 2, 9), 640.0), (day, 625.0)))  # fmt: skip
    acts = [SimpleNamespace(kind="demerger", ex_day=day, value=1.6)]
    ctx = SimpleNamespace(data=SimpleNamespace(actions=lambda symbol, market: acts))
    one = SimpleNamespace(symbol="ONE", left=10, splits=1.0, opened_on=date(2026, 2, 5))
    made = losses._prices(ctx, "IN", one, SimpleNamespace(rows=rows, adjusted=True), day)
    assert [c for _, c in made] == [1000, 1024, 625]
