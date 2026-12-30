"""Reconciliation, all accounts together, hidden concentration, momentum, ideas and questions."""

from __future__ import annotations

import importlib.util
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from decimal import Decimal as D
from pathlib import Path

import pytest

from finbuzz.core.db import Database
from finbuzz.models.contracts import Reply
from finbuzz.services.portfolio import reconcile
from finbuzz.services.portfolio.watch import _states

from .fakes import Fake
from .portfolio_help import answer, facts, market, payload, saved, table
from .service_help import run_capability

UPSTREAM = Path(__file__).parents[2] / "upstream/claude-trading-skills/skills/portfolio-manager"


@pytest.fixture
def web(settings):
    made = Database(settings.app_url)
    made.open()
    yield made
    made.close()


def _run(db, founder, name: str, data=None, **given) -> dict:
    models = {k: given.pop(k) for k in ("groq", "claude", "explain") if k in given}
    run = run_capability(
        db, founder, f"portfolio.{name}", given, data=data or market(), **models
    )  # fmt: skip
    assert run["status"] == "done", run["reason"]
    return run


@pytest.mark.skipif(not UPSTREAM.exists(), reason="needs the upstream copy")
def test_reconciling_gives_the_same_states_as_upstream() -> None:
    path = UPSTREAM / "scripts/reconcile_positions.py"
    spec = importlib.util.spec_from_file_location("upstream_reconcile", path)
    upstream = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(upstream)
    left = {"INFY": D(10), "ITC": D("2.50"), "SBIN": D(5), "TCS": D(3)}
    right = {"INFY": D("10.0"), "ITC": D(3), "SBIN": D(-5), "LT": D(1)}

    def shot(held):
        rows = [
            {
                "asset_type": "equity",
                "symbol": s,
                "quantity": str(abs(q)),
                "direction": "LONG" if q > 0 else "SHORT",
            }
            for s, q in held.items()
        ]
        at = datetime(2026, 1, 1, tzinfo=UTC).isoformat()
        about = {"schema_version": 1, "complete": True, "account_scope": "made_up"}
        return {**about, "as_of": at, "positions": rows}

    # The broker side may be short, the other side may not.
    theirs = upstream.reconcile(shot(right), shot(left))
    words = {"MATCH": "same", "BROKER_ONLY": "only in the portfolio",
             "MEMORY_ONLY": "only in the other list", "QUANTITY_MISMATCH": "other quantity",
             "DIRECTION_MISMATCH": "bought here, sold there"}  # fmt: skip
    wanted = {i["symbol"]: words[i["status"]] for i in theirs["items"]}
    assert {r.symbol: r.state for r in reconcile.compare(right, left)} == wanted


def test_trades_and_costs_are_compared_with_the_holdings(db, founder, web) -> None:
    data = market()
    day = str(date.today() - timedelta(60))
    trades = [
        {"day": day, "side": "buy", "symbol": "INFY", "quantity": 10, "price": 100, "charges": 20},
        {"day": day, "side": "buy", "symbol": "INFY", "quantity": 10, "price": 200, "charges": 20},
        {"day": day, "side": "buy", "symbol": "ITC", "quantity": 4, "price": 400, "charges": 0},
    ]  # fmt: skip
    held = [{"symbol": "INFY", "quantity": 20, "average_cost": 150},
            {"symbol": "ITC", "quantity": 5}, {"symbol": "SBIN", "quantity": 1}]  # fmt: skip
    saved(db, web, founder, data=data, trades=trades, holdings=held)

    run = _run(db, founder, "reconcile", data)

    rows = {r[0]: r for r in table(run, "Holdings against trades")}
    assert [rows[s][3] for s in ("INFY", "ITC", "SBIN")] == [
        "same", "other quantity", "only in the portfolio"
    ]  # fmt: skip
    # 150 a share as stated; the charges add two rupees to each.
    costs = {r[0]: r for r in table(run, "Cost")}
    assert [float(v) for v in costs["INFY"][1:4]] == [150, 150, 152]
    assert payload(run)["data"]["can_go_on"] is False
    assert run["result"]["status"] == "partial"


def test_the_journal_is_compared_too(db, founder, web) -> None:
    saved(db, web, founder, holdings=[{"symbol": "INFY", "quantity": 10}])
    run = _run(db, founder, "reconcile")
    assert table(run, "Holdings against the journal")[0][3] == "only in the portfolio"


def test_all_accounts_in_one_view(db, founder, web) -> None:
    data = market()
    saved(db, web, founder, "Mine", data=data, cash=100, holdings=[
        {"symbol": "INFY", "quantity": 10, "account": "Zerodha"},
        {"symbol": "INFY", "quantity": 5, "account": "Groww"}])  # fmt: skip
    saved(db, web, founder, "Mother", data=data, holdings=[{"symbol": "INFY", "quantity": 1}])
    run = _run(db, founder, "accounts", data)
    ((_, shares, *_),) = [r[:3] for r in table(run, "Each security in all accounts")]
    assert float(shares) == 16
    assert {(r[0], r[1]) for r in table(run, "Accounts")} == {
        ("Mine", "Zerodha"), ("Mine", "Groww"), ("Mine", "cash"), ("Mother", "not named")
    }  # fmt: skip
    total = sum(float(r[4]) for r in table(run, "Accounts"))
    assert total == pytest.approx(float(facts(run)["Value of all"]), abs=0.05)


def test_hidden_concentration_by_group_and_by_movement(db, founder, web) -> None:
    data = market()
    twin = data.bars("INFY", date.today() - timedelta(500), adjusted=False).rows
    data.share("TCS", start=twin[0].day, closes=[r.close * 2 for r in twin], sector="IT")
    data.share("TITAN", start=twin[0].day, days=len(twin), price=300, wiggle=1, seed=77)
    held = [{"symbol": s, "quantity": 10} for s in ("INFY", "TCS", "TITAN", "ITC")]
    saved(db, web, founder, data=data, holdings=held)
    run = _run(db, founder, "hidden", data)
    assert table(run, "Same business group")[0][:2] == ["Tata", "TCS, TITAN"]
    together = table(run, "Move together")
    assert [r[0] for r in together] == ["INFY, TCS"] and float(together[0][2]) > 0.99
    assert "not checked" in " ".join(payload(run)["notes"])


def test_momentum_of_every_holding_against_the_index(db, founder, web) -> None:
    data = market(days=400)
    saved(db, web, founder, data=data, holdings=[
        {"symbol": "INFY", "quantity": 10}, {"symbol": "MIXETF", "quantity": 1}])  # fmt: skip
    run = _run(db, founder, "momentum", data)
    row = next(r for r in table(run, "Momentum") if r[0] == "INFY")
    rows = data.bars("INFY", date.today() - timedelta(700)).rows
    then = [r for r in rows if r.day <= rows[-1].day - timedelta(91)][-1].close
    assert float(row[2]) == pytest.approx(100 * (rows[-1].close / then - 1), abs=0.01)


def test_ideas_are_watched_beside_the_holdings(db, founder, web) -> None:
    data = market()
    saved(db, web, founder, data=data, holdings=[{"symbol": "INFY", "quantity": 10}])
    made = run_capability(
        db,
        founder,
        "journal.new_idea",
        {"symbol": "ITC", "statement": "Made up", "stop": 100000, "review_every": 1},
        data=data,
    )
    if made["status"] == "paused":
        answer(db, web, founder, made, data=data)
    run = _run(db, founder, "ideas", data)
    states = {r[0]: r[1] for r in table(run, "Ideas and holdings")}
    assert states["INFY"] == "held without a written idea"
    assert states["ITC"] == "nothing to do"


@pytest.mark.parametrize(
    ("quantity", "short", "price", "says"),
    [
        (None, False, 90, []), (0, False, 90, []), (0, False, 210, []),
        (5, False, 90, ["the stop is passed"]), (5, False, 100, ["the stop is passed"]),
        (5, False, 210, ["the target is reached"]), (5, False, 150, []),
    ],
)  # fmt: skip
def test_only_a_bought_idea_raises_an_alarm(quantity, short, price, says) -> None:
    idea = {"quantity": quantity, "short": short, "stop": "100", "target": "200",
            "next_review": None}  # fmt: skip
    assert _states(idea, Decimal(price), "2026-12-30", True) == says


def test_a_question_is_answered_by_code_with_words_of_a_model(db, founder, web) -> None:
    data = market()
    saved(db, web, founder, data=data, holdings=[
        {"symbol": "INFY", "quantity": 10}, {"symbol": "HDFCBANK", "quantity": 5}])  # fmt: skip
    pick = Reply(text="{}", data={"view": "group", "name": "banks"})
    groq = Fake(pick)
    run = _run(db, founder, "ask", data, question="How much of it is in banks?", groq=groq)
    price = data.bars("HDFCBANK", date.today() - timedelta(20), adjusted=False).last.close
    other = data.bars("INFY", date.today() - timedelta(20), adjusted=False).last.close
    share = 100 * 5 * price / (5 * price + 10 * other)
    assert float(facts(run)["Known part"]) == pytest.approx(share, abs=0.01)
    # The question goes out, the holdings do not.
    assert "INFY" not in str([r.messages for _, r in groq.seen])


def test_a_question_nobody_can_answer_from_holdings_says_so(db, founder, web) -> None:
    saved(db, web, founder, holdings=[{"symbol": "INFY", "quantity": 10}])
    groq = Fake(Reply(text="{}", data={"view": "none", "name": ""}))
    run = run_capability(db, founder, "portfolio.ask", {"question": "Will INFY rise?"},
                         data=market(), groq=groq)  # fmt: skip
    assert run["result"]["payload"] is None and "holdings" in run["reason"]


def test_a_snapshot_keeps_quantities_prices_and_a_fingerprint(db, founder, web) -> None:
    data = market()
    saved(db, web, founder, data=data, holdings=[{"symbol": "INFY", "quantity": 10}])
    one, two = (_run(db, founder, "collect", data) for _ in range(2))
    first, second = (payload(r)["data"] for r in (one, two))
    assert first["positions"][0]["quantity"] == "10" and first["hash"] == second["hash"]
    saved(db, web, founder, data=data, holdings=[{"symbol": "INFY", "quantity": 11}])
    assert payload(_run(db, founder, "collect", data))["data"]["hash"] != first["hash"]


def test_dollars_become_rupees_at_a_dated_rate(db, founder, web) -> None:
    data = market()
    start = date.today() - timedelta(20)
    count = sum((start + timedelta(n)).weekday() < 5 for n in range(21))
    data.share("AAPL", start=start, closes=[200.0] * count, market="US")
    data.share("USDINR", start=start, closes=[90.0] * count, market="FX", kind="currency")
    saved(db, web, founder, "US", data=data, market="US", cash=50,
          holdings=[{"symbol": "AAPL", "quantity": 2}])  # fmt: skip
    saved(db, web, founder, "India", data=data, cash=1000,
          holdings=[{"symbol": "INFY", "quantity": 1}])  # fmt: skip
    run = _run(db, founder, "accounts", data)
    infy = data.bars("INFY", date.today() - timedelta(20), adjusted=False).last.close
    assert float(facts(run)["Value of all"]) == pytest.approx(450 * 90 + 1000 + infy, abs=0.02)
    # Adding rupees and dollars without a rate is refused.
    both = run_capability(db, founder, "portfolio.health", {"portfolio": ""}, data=data)
    assert both["result"]["payload"] is None and "two currencies" in both["reason"]


# What cannot be measured is not zero


def test_too_few_common_days_leave_the_movement_unknown(db, founder, web) -> None:
    """INFY and HDFCBANK are measured; the new share has 30 days of prices."""
    data = market()
    data.share("NEWCO", start=date.today() - timedelta(42), days=30, price=100, wiggle=1, seed=5)
    held = [{"symbol": s, "quantity": 10} for s in ("INFY", "HDFCBANK", "NEWCO")]
    saved(db, web, founder, data=data, holdings=held)
    run = _run(db, founder, "hidden", data)
    assert run["result"]["status"] == "partial" and facts(run)["Sets that move together"] == 0
    assert "NEWCO" in " ".join(payload(run)["notes"])
    assert "not known for 1 of them" in payload(run)["headline"]


def test_with_no_pair_measured_there_is_no_number(db, founder, web) -> None:
    data = market(days=30)
    saved(db, web, founder, data=data, holdings=[{"symbol": s, "quantity": 10}
                                                 for s in ("INFY", "HDFCBANK")])  # fmt: skip
    run = _run(db, founder, "hidden", data)
    assert facts(run)["Sets that move together"] is None
    assert "is not known" in payload(run)["headline"]


def test_one_holding_alone_moves_with_nothing(db, founder, web) -> None:
    saved(db, web, founder, holdings=[{"symbol": "INFY", "quantity": 10}])
    run = _run(db, founder, "hidden")
    assert run["result"]["status"] == "ok" and facts(run)["Sets that move together"] == 0


def test_every_business_group_says_where_it_comes_from() -> None:
    from finbuzz.services.portfolio.watch import _business

    known = _business()
    assert known["verified"] is False
    members = [s for g in known["groups"].values() for s in g["members"]]
    assert len(members) == len(set(members)) and {"TMPV", "TMCV"} <= set(members)
    for name, group in known["groups"].items():
        assert "not checked" in group["from"], name


def test_the_answer_says_that_a_group_is_not_checked(db, founder, web) -> None:
    data = market()
    for symbol in ("TMPV", "TMCV"):
        data.share(symbol, start=date.today() - timedelta(420), days=299, price=500, wiggle=1,
                   seed=ord(symbol[2]))  # fmt: skip
    saved(db, web, founder, data=data, holdings=[{"symbol": s, "quantity": 10}
                                                 for s in ("TMPV", "TMCV")])  # fmt: skip
    run = _run(db, founder, "hidden", data)
    ((name, held, _, source),) = table(run, "Same business group")
    assert (name, held) == ("Tata", "TMCV, TMPV") and "not checked" in source


def test_momentum_counts_only_what_was_measured(db, founder, web) -> None:
    data = market()
    data.share("NEWCO", start=date.today() - timedelta(42), days=30, price=100, wiggle=1, seed=5)
    saved(db, web, founder, data=data, holdings=[{"symbol": s, "quantity": 10}
                                                 for s in ("INFY", "NEWCO")])  # fmt: skip
    run = _run(db, founder, "momentum", data)
    assert "of 1 measured" in payload(run)["headline"] and run["result"]["status"] == "partial"
    assert "Not measured: NEWCO" in " ".join(payload(run)["notes"])


@pytest.mark.parametrize(
    ("bought", "factor", "held"), [(30, 4 / 3, 40), (10, 4 / 3, 13), (19, 20 / 19, 20)]
)
def test_a_bonus_in_odd_numbers_still_agrees(db, founder, web, bought, factor, held) -> None:
    data = market()
    data.bonus("INFY", date.today() - timedelta(30), factor)
    day = str(date.today() - timedelta(60))
    trades = [{"day": day, "side": "buy", "symbol": "INFY", "quantity": bought, "price": 100,
               "charges": 0}]  # fmt: skip
    saved(db, web, founder, data=data, trades=trades,
          holdings=[{"symbol": "INFY", "quantity": held}])  # fmt: skip
    run = _run(db, founder, "reconcile", data)
    assert table(run, "Holdings against trades")[0][3] == "same"
    assert ("part of a share" in " ".join(payload(run)["notes"])) is (held == 13)
