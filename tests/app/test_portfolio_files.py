"""From a statement to a saved portfolio, by the form's capability and by the workflow."""

from __future__ import annotations

import pytest

from finbuzz import sandbox
from finbuzz.core.db import Database
from finbuzz.files import store
from finbuzz.harness import approvals
from finbuzz.harness.engine import Run

from . import file_samples as make
from .portfolio_help import (
    ISIN,
    NOBODY,
    Stopped,
    answer,
    facts,
    flow,
    flow_on,
    market,
    payload,
    stop_at,
    table,
    versions,
    waiting,
)
from .service_help import go_on, run_capability

pytestmark = pytest.mark.skipif(bool(sandbox.unavailable()), reason="needs the macOS sandbox")
STATEMENT = [
    ["Holdings statement for stocks as on 31-03-2026"], [],
    ["Stock Name", "ISIN", "Quantity", "Average buy price", "Buy value", "Closing price",
     "Closing value", "Unrealised P&L"],
    ["INFY (made up)", ISIN["INFY"], 10, 100.5, 1005, 120, 1200, 195],
    ["Nobody Knows Ltd", NOBODY, 3, 50, 150, 40, 120, -30],
]  # fmt: skip


@pytest.fixture
def web(settings):
    made = Database(settings.app_url)
    made.open()
    yield made
    made.close()


@pytest.fixture
def file(db, founder, settings) -> str:
    store.use(settings.finbuzz_data_dir)
    return str(store.save(db, founder, "made-up.csv", make.csv(STATEMENT)).id)


def test_a_statement_becomes_a_portfolio_and_the_lost_row_stays(
    db, founder, web, owner, file
) -> None:
    run = run_capability(db, founder, "portfolio.save", {"file": file}, data=market())
    assert run["status"] == "paused", run["reason"]
    assert "1 of them were not matched" in waiting(db, founder)[0]["says"]
    # The file may be gone by the time the person says yes.
    store.delete(web, founder, file)
    done = answer(db, web, founder, run, data=market())

    rows = versions(owner)[0]["content"]["rows"]
    assert [(r["symbol"], r["quantity"], r["price_day"]) for r in rows] == [
        ("INFY", "10", "2026-03-31"), ("", "3", "2026-03-31"),
    ]  # fmt: skip
    assert facts(done)["Not matched"] == 1 and done["result"]["status"] == "partial"


def test_a_file_for_this_computer_only_stays_so_after_saving(db, founder, web, file) -> None:
    run = run_capability(db, founder, "portfolio.save", {"file": file}, data=market())
    answer(db, web, founder, run, data=market())

    shown = run_capability(db, founder, "portfolio.show", {"portfolio": "Main"}, data=market())

    assert not all(s["rights"]["ai_process"] for s in shown["result"]["sources"])


def test_the_workflow_asks_once_and_saves_what_was_shown(db, founder, web, owner, file) -> None:
    run = flow(db, founder, "portfolio-import", {"file": file, "name": "Broker"})
    assert run["status"] == "paused", run["reason"]
    (asked,) = waiting(db, founder)
    assert len(asked["given"]["draft"]["rows"]) == 2
    approvals.decide(web, founder, asked["id"], True)

    done = flow_on(db, founder, run["id"])

    assert done["status"] == "done" and waiting(db, founder) == []
    assert [(v["name"], v["version"]) for v in versions(owner)] == [("Broker", 1)]
    assert versions(owner)[0]["content"] == asked["given"]["draft"]


@pytest.mark.parametrize("before", [True, False])
def test_a_workflow_stopped_anywhere_goes_on_and_saves_once(
    db, founder, web, owner, file, monkeypatch, before
) -> None:
    whole = flow(db, founder, "portfolio-import", {"file": file, "name": "Count"})
    approvals.decide(web, founder, waiting(db, founder)[0]["id"], True)
    count = len(flow_on(db, founder, whole["id"])["steps"])
    real = Run._save
    for number in range(1, count + 1):
        name = f"P{number}"
        run_id = None
        stop_at(monkeypatch, number, before=before)
        for _ in range(6):
            try:
                run = flow_on(db, founder, run_id) if run_id else flow(
                    db, founder, "portfolio-import", {"file": file, "name": name}
                )  # fmt: skip
            except Stopped:
                monkeypatch.setattr(Run, "_save", real)
                run_id = owner.execute(
                    "SELECT id FROM runs ORDER BY created_at DESC LIMIT 1"
                ).fetchone()[0]
                continue
            run_id = run["id"]
            if run["status"] == "done":
                break
            for asked in waiting(db, founder):
                approvals.decide(web, founder, asked["id"], True)
        assert run["status"] == "done" and run["result"]["status"] == "partial", run["reason"]
        monkeypatch.setattr(Run, "_save", real)
        assert [v["version"] for v in versions(owner) if v["name"] == name] == [1], number
        assert len({s["key"] for s in run["steps"]}) == len(run["steps"]) == count


def test_trades_come_from_a_file_of_their_own(db, founder, web, owner, settings) -> None:
    store.use(settings.finbuzz_data_dir)
    book = [
        ["Symbol", "ISIN", "Trade Date", "Exchange", "Segment", "Series", "Trade Type", "Quantity",
         "Price", "Trade ID", "Order ID", "Order Execution Time"],
        ["INFY", ISIN["INFY"], "2026-01-05", "NSE", "EQ", "EQ", "buy", 10, 1400, 1, 2,
         "2026-01-05T10:00:00"],
    ]  # fmt: skip
    trades = str(store.save(db, founder, "trades.csv", make.csv(book)).id)
    given = {"holdings": [{"symbol": "INFY", "quantity": 10}], "trades_file": trades}
    run = run_capability(db, founder, "portfolio.save", given, data=market())
    assert run["status"] == "paused", run["reason"]
    answer(db, web, founder, run, data=market())

    (trade,) = versions(owner)[0]["content"]["trades"]
    assert (trade["day"], trade["side"], trade["symbol"], trade["quantity"], trade["price"]) == (
        "2026-01-05", "buy", "INFY", "10", "1400",
    )  # fmt: skip


def test_a_draft_saves_nothing(db, founder, owner, file) -> None:
    run = run_capability(db, founder, "portfolio.draft", {"file": file}, data=market())

    assert run["status"] == "done" and versions(owner) == []
    assert payload(run)["data"]["replaces"] == 0
    assert len(table(run, "Rows that need a look")) == 1
    assert go_on(db, founder, run["id"], data=market())["status"] == "done"


def test_a_row_without_a_number_leaves_every_limit_open(db, founder, web, settings) -> None:
    """The row is not in the portfolio, so no percent of the whole is known."""
    store.use(settings.finbuzz_data_dir)
    rows = [*STATEMENT[:4], ["ITC (made up)", ISIN["ITC"], "many", 50, 150, 40, 120, -30]]
    held = str(store.save(db, founder, "holes.csv", make.csv(rows)).id)
    run = run_capability(db, founder, "portfolio.save", {"file": held}, data=market())
    answer(db, web, founder, run, data=market())
    limits = [{"what": "one_holding", "most": 100}, {"what": "symbol", "name": "ITC", "most": 5}]

    seen = run_capability(db, founder, "portfolio.health", {"limits": limits}, data=market())

    assert [r[1] for r in table(seen, "Your limits")] == ["not verified"] * 2
    assert "many" in str(table(seen, "Rows that need a look"))


def test_the_warnings_of_both_files_stay(db, founder, web, owner, settings) -> None:
    store.use(settings.finbuzz_data_dir)
    book = [
        ["Symbol", "ISIN", "Trade Date", "Exchange", "Segment", "Series", "Trade Type", "Quantity",
         "Price", "Trade ID", "Order ID", "Order Execution Time"],
        ["INFY", ISIN["INFY"], "2026-01-05", "NSE", "EQ", "EQ", "buy", 10, 1400, 1, 2,
         "2026-01-05T10:00:00"],
        ["ITC", ISIN["ITC"], "2026-01-05", "NSE", "EQ", "EQ", "buy", "several", 1400, 1, 2,
         "2026-01-05T10:00:00"],
    ]  # fmt: skip
    trades = str(store.save(db, founder, "trades.csv", make.csv(book)).id)
    held = str(store.save(db, founder, "held.csv", make.csv(STATEMENT[:4])).id)
    given = {"file": held, "trades_file": trades}
    run = run_capability(db, founder, "portfolio.save", given, data=market())
    answer(db, web, founder, run, data=market())
    (saved,) = versions(owner)
    assert "several" in str(saved["content"]["unused"]) and saved["content"]["doubt"]
    # A lost trade changes the return, not what is held.
    assert saved["content"]["holes"] == ""
