# ruff: noqa: F811
"""The trade workflows from the loss stop to the check before an order, for India and the US.

All shares and prices are made up. COIL draws a contraction, BURST jumps out of a quiet stretch and
HAMMER is sold hard and closes strong, all on the last finished day."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest

from finbuzz import sandbox
from finbuzz.data import order
from finbuzz.data.contracts import Bar
from finbuzz.harness import approvals
from finbuzz.services import saving
from finbuzz.services.kit import CAPABILITIES, Answer, Capability, Given
from finbuzz.services.registry import get
from finbuzz.services.screens.strength import BENCHMARK
from finbuzz.upstream import source
from finbuzz.web.render import _templates
from finbuzz.workflows.library import ready

from . import test_screens_vcp as coil
from .fake_data import FakeData, weekdays
from .portfolio_help import flow, flow_on, parts, waiting
from .service_help import run_capability
from .test_risk_gate import sold
from .test_workflows import web  # noqa: F401

sandboxed = [
    pytest.mark.skipif(bool(sandbox.unavailable()), reason="needs the macOS sandbox"),
    pytest.mark.skipif(not source.HOME.is_dir(), reason="the original skills are not here"),
]
pytestmark = sandboxed
LONG = 260
NAMES = ["COIL", "BURST", "HAMMER", "QUIET"]
OPEN = {"posture": "NEW_ENTRY_ALLOWED"}
TRADES = [w for w in ready().values() if any(s.uses == "risk.check_trade" for s in w.steps)]


class ResultsInput(Given):
    """The boxes that the workflow fills in the two services of the news part."""

    index: str = ""
    symbols: list[str] = []
    back: int = 14
    least_gap: float = 3


def graded(ctx, given: ResultsInput) -> Answer:
    rows = [{"symbol": "BURST", "grade": "A", "move": 6.0}]
    return Answer(headline="Shares graded: 1.", data={"shares": rows})


def drifting(ctx, given: ResultsInput) -> Answer:
    assert given.back == 35 and given.least_gap == 3
    rows = [{"symbol": "BURST", "stage": "breakout", "stop": 99.4}]
    return Answer(headline="Shares that jumped: 1. 1 of them rise again.", data={"shares": rows})


@pytest.fixture(autouse=True)
def news_part(monkeypatch):
    """Stand-ins with the ids and the `data` that the news part gives. They grade nothing."""
    get("charts.look")  # So that every real service is known first.
    for name, run in (("news.reactions", graded), ("news.drift", drifting)):
        made = Capability(name, "Events & News Lab", name, "stand-in", ResultsInput, run,
                          private=True)  # fmt: skip
        monkeypatch.setitem(CAPABILITIES, name, made)


def finished(market: str) -> list[date]:
    """The last weekdays whose prices are final."""
    done = order.over(market, datetime.now(UTC))
    return [d for d in weekdays(done - timedelta(LONG * 7 // 5 + 10), LONG + 20) if d <= done][
        -LONG:
    ]


def candle(day: date, price: float, volume: float = 200_000) -> Bar:
    return Bar(day=day, open=price, high=price * 1.005, low=price * 0.995, close=price,
               volume=volume)  # fmt: skip


def listed(market: str = "IN", days: list[date] | None = None) -> FakeData:
    today = days[-1] + timedelta(1) if days else saving.local_day(market)
    days = days or finished(market)
    made = FakeData(today=today)
    drawn = coil.drawn()[-LONG:]
    dates = days[-len(drawn) :]
    quiet = [candle(d, 100.0) for d in days]
    jump = Bar(day=days[-1], open=100, high=106.5, low=99.5, close=106, volume=1_000_000)
    up = [100.0] * (LONG - 112) + [100.0 + n for n in range(101)]
    fall = up + [200 - 2.8 * n for n in range(1, 11)]
    low = Bar(day=days[-1], open=170, high=172, low=160, close=171, volume=4_000_000)
    hammer = [candle(d, p, 2_000_000) for d, p in zip(days, fall, strict=False)]
    for name, bars in (
        ("COIL", [b.model_copy(update={"day": d}) for b, d in zip(drawn, dates, strict=True)]),
        ("BURST", [*quiet[:-1], jump]), ("HAMMER", [*hammer, low]), ("QUIET", quiet),
    ):  # fmt: skip
        made.bars_of(name, bars, market)
    made.share("TCS", start=days[0], closes=[100.0] * LONG, market=market)  # In the journal.
    made.share(BENCHMARK[market], start=days[0], days=LONG, price=100, trend=0.02, kind="index",
               market=market)  # fmt: skip
    made.event("results", today + timedelta(60), "Far away", "COIL", market=market)
    return made


@pytest.fixture
def ready_to_trade(db, founder):
    """Limits are saved and one closed trade with a small gain is in the journal."""
    for market in ("IN", "US"):
        run_capability(db, founder, "risk.set_limits", {"account": 500_000, "market": market})
        with db.space(founder.tenant_id) as conn:
            sold(conn, 101, 20, market=market)


def go(db, web, user, run: dict, *answers: bool, data) -> dict:
    """The person's answers, one after the other, each with the question it was given to."""
    for yes in answers:
        assert run["status"] == "paused", run["reason"]
        (asked,) = [w for w in waiting(db, user) if w["run_id"] == run["id"]]
        assert approvals.decide(web, user, asked["id"], yes)
        run = flow_on(db, user, run["id"], data=data)
    return run


def left(run: dict) -> dict:
    return dict(x.split(": ", 1) for x in run["result"]["payload"]["left_out"])


def ideas(db, user) -> list[dict]:
    with db.space(user.tenant_id) as conn:
        return conn.execute(
            "SELECT id, symbol, planned_entry, stop, about ->> 'source' AS source, market, status "
            "FROM theses WHERE symbol <> 'TCS'"
        ).fetchall()


def test_the_trade_workflows_are_the_six_we_mean() -> None:
    assert {w.id for w in TRADES} == {
        "swing-opportunity-daily", "swing-momentum-daily", "swing-canslim-daily",
        "swing-reversal-daily", "stockbee-ep-daily", "earnings-weekly",
    }  # fmt: skip


@pytest.mark.parametrize("workflow", TRADES, ids=lambda w: w.id)
def test_no_trade_workflow_can_skip_the_loss_stop_a_yes_or_a_day_without_new_trades(workflow):
    """By its file: nothing is looked for before the loss stop, and no size without a yes."""
    steps = {s.id: s for s in workflow.steps}
    for step in workflow.steps:
        looks = step.uses.startswith(("screens.", "news.", "charts.look"))
        if looks and step.id != "candidates":
            wants = {c.value: c for c in step.conditions}
            assert wants["$gate.allowed"].than is True, step.id
            assert set(wants["$input.posture"].than) == {"NEW_ENTRY_ALLOWED", "not known"}
        if step.uses == "risk.position_size":
            assert step.conditions[0].value == "$chart_fits.symbol"
    assert steps["chart_fits"].uses == "approve"
    assert steps["keep"].conditions[0].value == "$size.shares"
    assert steps["check"].conditions[0].value == "$keep.id"
    assert "posture" in workflow.required and "default" not in workflow.inputs["posture"]
    uses = {s.uses for s in workflow.steps}
    assert not {u for u in uses if u.startswith(("paper.", "orders.", "broker."))}
    for name in ("entry", "stop", "why", "account", "symbol"):
        assert "default" not in workflow.inputs[name], name


@pytest.mark.parametrize("market", ["IN", "US"])
def test_the_first_time_shows_the_candidates_of_each_screen(db, founder, ready_to_trade, market):
    given = {**OPEN, "symbols": NAMES, "market": market}
    run = flow(db, founder, "swing-opportunity-daily", given, data=listed(market))
    held = parts(run)
    found = held["candidates"]["data"]
    assert found["found_by"] == {
        "BURST": ["Momentum burst"], "COIL": ["Contraction"],
        # Its last day is far wider than those before, which counts as a burst too.
        "HAMMER": ["Momentum burst", "Exhaustion hammer"],
    }, left(run)  # fmt: skip
    assert held["gate"]["data"]["allowed"] is True
    # No growth figures are in this made-up world, and the first line says what did not run.
    assert "CANSLIM" in run["result"]["payload"]["headline"]
    assert run["result"]["payload"]["headline"].startswith("3 shares were found by 3 screens")
    assert left(run)["chart"] == "runs only if symbol is given"
    assert run["status"] == "done" and ideas(db, founder) == []


@pytest.mark.parametrize("market", ["IN", "US"])
def test_one_share_goes_from_the_chart_to_the_check_before_an_order(
    db, founder, web, ready_to_trade, market
):
    data = listed(market)
    given = {**OPEN, "symbols": NAMES, "market": market, "symbol": "COIL", "entry": 98.7,
             "stop": 92.6, "target": 116, "why": "Quiet base near the high", "account": 500_000,
             "wrong_if": ["It closes below 92"], "open_risk": 0, "intent": "order"}  # fmt: skip
    run = flow(db, founder, "swing-opportunity-daily", given, data=data)
    [asked] = waiting(db, founder)
    assert "COIL closed at 97" in asked["says"] and "trend: up" in asked["says"]
    run = go(db, web, founder, run, True, data=data)
    [asked] = waiting(db, founder)
    assert "Nothing is bought or sold" in asked["says"] and ideas(db, founder) == []
    run = go(db, web, founder, run, True, True, data=data)
    assert run["status"] == "done", run["reason"]
    held = parts(run)
    # 1% of 500,000 is 5000 to lose. Without charges 5000 / (98.7 - 92.6) = 819 shares at most.
    size = held["size"]["data"]
    assert 700 < size["shares"] <= 819 and float(size["loss"]) <= 5000
    assert held["candidates"]["headline"].startswith("COIL was found by 1 of 3 screens")
    [idea] = ideas(db, founder)
    assert (idea["symbol"], float(idea["planned_entry"]), float(idea["stop"])) == (
        "COIL", 98.7, 92.6)  # fmt: skip
    assert idea["source"] == "swing-opportunity-daily" and idea["market"] == market
    assert idea["status"] == "idea"  # Kept, not bought.
    assert "check" in held and "plan" in held


def test_a_no_to_the_chart_keeps_nothing(db, founder, web, ready_to_trade) -> None:
    data = listed()
    given = {**OPEN, "symbols": NAMES, "symbol": "BURST", "entry": 106, "stop": 99,
             "why": "Jump", "account": 500_000}  # fmt: skip
    run = go(db, web, founder, flow(db, founder, "swing-momentum-daily", given, data=data), False,
             data=data)  # fmt: skip
    assert "you said no" in run["reason"] and ideas(db, founder) == []
    assert set(parts(run)) == {"gate", "burst", "chart"}


@pytest.mark.parametrize(("workflow", "symbol", "step", "fits"), [
    ("swing-momentum-daily", "BURST", "burst", ["BURST", "HAMMER"]),
    ("swing-reversal-daily", "HAMMER", "hammer", ["HAMMER"]),
])  # fmt: skip
@pytest.mark.parametrize("market", ["IN", "US"])
def test_the_one_pattern_workflows_find_their_share_and_keep_it(
    db, founder, web, ready_to_trade, workflow, symbol, step, fits, market
):
    data = listed(market)
    given = {**OPEN, "symbols": NAMES, "market": market, "symbol": symbol, "entry": 107,
             "stop": 99.4, "why": "As drawn", "account": 500_000}  # fmt: skip
    run = go(db, web, founder, flow(db, founder, workflow, given, data=data), True, True, True,
             data=data)  # fmt: skip
    assert run["status"] == "done", run["reason"]
    held = parts(run)
    assert held[step]["data"]["fits"] == fits
    assert run["result"]["payload"]["headline"] == held[step]["headline"]
    assert [i["symbol"] for i in ideas(db, founder)] == [symbol]
    # The person only watches it, so the check approves no order.
    assert "check" in held


def test_an_event_share_goes_the_same_way(db, founder, web, ready_to_trade) -> None:
    data = listed()
    day = finished("IN")[-1].isoformat()
    events = [{"symbol": "BURST", "day": day, "kind": "results", "what": "record quarter"}]
    given = {**OPEN, "events": events, "symbols": NAMES, "symbol": "BURST", "entry": 106,
             "stop": 99.4, "why": "Results far above", "account": 500_000}  # fmt: skip
    run = go(db, web, founder, flow(db, founder, "stockbee-ep-daily", given, data=data), True,
             True, True, data=data)  # fmt: skip
    held = parts(run)
    assert held["pivots"]["data"]["events"][0]["symbol"] == "BURST"
    assert [i["source"] for i in ideas(db, founder)] == ["stockbee-ep-daily"]


def test_a_share_after_its_results_goes_the_same_way(db, founder, web, ready_to_trade) -> None:
    data = listed()
    first = flow(db, founder, "earnings-weekly", {**OPEN, "symbols": NAMES}, data=data)
    assert set(parts(first)) == {"gate", "graded", "drift"} and first["status"] == "done"
    given = {**OPEN, "symbols": NAMES, "symbol": "BURST", "entry": 107, "stop": 99.4,
             "why": "Margins rose and the outlook was raised", "account": 500_000}  # fmt: skip
    run = flow(db, founder, "earnings-weekly", given, data=data)
    [asked] = waiting(db, founder)
    assert "read the results of BURST yourself" in asked["says"]
    run = go(db, web, founder, run, True, True, True, data=data)
    assert run["status"] == "done", run["reason"]
    assert "check" in parts(run)
    assert [(i["symbol"], i["source"]) for i in ideas(db, founder)] == [
        ("BURST", "earnings-weekly")]  # fmt: skip


def test_a_day_without_new_trades_looks_for_nothing(db, founder, ready_to_trade) -> None:
    """Its first line says so. "New trades are allowed" of the loss stop would say the opposite."""
    for workflow in TRADES:
        given = {"posture": "CASH_PRIORITY", "symbols": NAMES}
        if "events" in workflow.required:
            given["events"] = [{"symbol": "BURST", "day": "2026-01-05", "kind": "results"}]
        run = flow(db, founder, workflow.id, given, data=listed())
        assert set(parts(run)) == {"gate"}, workflow.id
        assert "posture is one of NEW ENTRY ALLOWED, not known" in str(left(run))
        first = run["result"]["payload"]["headline"]
        assert first.endswith("did not run, because posture is CASH PRIORITY."), workflow.id
        assert run["result"]["status"] == "ok", workflow.id
        page = _templates.env.get_template("view.html").render(run=run)
        assert page.index("posture is CASH PRIORITY.") < page.index("New trades are allowed")


def test_a_loss_beyond_the_limit_stops_every_search(db, founder, ready_to_trade) -> None:
    with db.space(founder.tenant_id) as conn:
        for n in range(12):  # Each bought ten shares at 100 and sold them at 1.
            sold(conn, 1, 0, symbol=f"S{n}")
    run = flow(db, founder, "swing-momentum-daily", {**OPEN, "symbols": NAMES}, data=listed())
    assert set(parts(run)) == {"gate"}
    assert run["result"]["payload"]["headline"].startswith("Stop: no new trades now")


def test_without_saved_limits_it_says_what_to_do_first(db, founder) -> None:
    run = flow(db, founder, "swing-canslim-daily", {**OPEN, "symbols": NAMES}, data=listed())
    assert "save your risk limits first" in run["reason"]


def test_a_pivot_without_a_list_says_in_plain_words_what_the_screen_beside_it_lacks(
    db, founder, ready_to_trade
) -> None:
    events = [{"symbol": "BURST", "day": "2026-01-05", "kind": "results"}]
    run = flow(db, founder, "stockbee-ep-daily", {**OPEN, "events": events}, data=listed())
    why = "give an index or your own list of symbols, one of the two"
    assert left(run)["burst"] == f"Momentum burst screen: {why}"


def test_without_a_reason_of_your_own_nothing_is_kept(db, founder, web, ready_to_trade) -> None:
    data = listed()
    given = {**OPEN, "symbols": NAMES, "symbol": "BURST", "entry": 106, "stop": 99,
             "account": 500_000}  # fmt: skip
    run = go(db, web, founder, flow(db, founder, "swing-momentum-daily", given, data=data), True,
             data=data)  # fmt: skip
    assert run["status"] == "done" and "statement" in left(run)["keep"]
    assert ideas(db, founder) == [] and "check" not in parts(run)


def test_a_beginner_with_an_empty_journal_is_told_the_way_to_the_candidates(db, founder):
    """Seen in the trial of 26 December: every trade workflow stopped here without a way on."""
    run_capability(db, founder, "risk.set_limits", {"account": 500_000, "market": "IN"})
    asked = {**OPEN, "symbols": NAMES}
    first = flow(db, founder, "swing-opportunity-daily", asked, data=listed())
    [step] = [t for t in parts(first)["gate"]["tables"] if t["title"] == "What to do next"]
    assert "Say it once" in step["rows"][0][1] and "burst" in left(first)
    run_capability(db, founder, "risk.say_once", {"first_trade": True})
    second = flow(db, founder, "swing-opportunity-daily", asked, data=listed())
    assert parts(second)["candidates"]["data"]["found_by"]["COIL"] == ["Contraction"]
