"""Every example of these two services runs, or says in plain words what is missing."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from finbuzz.services.registry import all_capabilities

from .fake_data import FakeData
from .service_help import run_capability

OURS = sorted(i for i in all_capabilities() if i.startswith(("risk.", "journal.")))
# These need something the example cannot hold: a saved idea, limits, a chosen fall, a rate.
SAYS = {
    "risk.true_cost": "the rule book has no rule", "risk.loss_stop": "save your risk limits first",
    "risk.check_trade": "save your risk limits first", "risk.crisis_replay": "no prices for these",
    "risk.stop_rule": "no such rule", "risk.check_log": "not checked a trade",
    "journal.results": "no finished trade", "journal.from_file": "no such file",
}  # fmt: skip


def world() -> FakeData:
    fake = FakeData()
    start = date.today() - timedelta(300)
    for n, symbol in enumerate(("INFY", "HDFCBANK", "NIFTY50", "NIFTYBEES", "SMALLCO")):
        fake.share(symbol, start=start, days=210, wiggle=1, seed=n)
    fake.event("results", date.today() + timedelta(5), "Results", "INFY")
    return fake


@pytest.mark.parametrize("name", OURS)
def test_the_example_works_or_says_what_is_missing(db, founder, name) -> None:
    held = all_capabilities()[name]
    run = run_capability(db, founder, name, held.example, data=world())
    if name == "risk.allow_orders":
        assert run["status"] == "paused"
        return
    assert run["status"] == "done", run["reason"]
    if run["result"]["payload"] is None:
        wanted = SAYS.get(name, "no such idea")
        assert wanted in run["reason"] and ("idea" in held.example or name in SAYS)


def test_everything_that_changes_records_is_marked_and_private() -> None:
    writes = {n for n in OURS if all_capabilities()[n].writes}
    reads = {"journal.ideas", "journal.idea", "journal.results"}
    assert writes == {n for n in OURS if n.startswith("journal.")} - reads | {
        "risk.set_limits", "risk.set_rule", "risk.stop_rule", "risk.stop_orders",
        "risk.allow_orders", "risk.check_trade", "risk.say_once",
    }  # fmt: skip
    assert all(all_capabilities()[n].private for n in writes | reads)
