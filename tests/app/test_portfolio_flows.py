"""The ready workflows of part 5, also when they are stopped between any two steps."""

from __future__ import annotations

import pytest

from finbuzz.core.db import Database
from finbuzz.harness import approvals
from finbuzz.harness.engine import Run
from finbuzz.models.contracts import Reply
from finbuzz.workflows.library import ready

from .fakes import Fake
from .portfolio_help import Stopped, flow, flow_on, market, parts, saved, stop_at, versions, waiting

HELD = [{"symbol": "INFY", "quantity": 20}, {"symbol": "HDFCBANK", "quantity": 30}]
BUILD = {"shares": ["ITC", "SUNPHARMA"], "limits": [{"what": "group", "name": "banks",
                                                     "most": 20}]}  # fmt: skip
TARGETS = [{"what": "symbol", "name": "INFY", "percent": 70},
           {"what": "symbol", "name": "HDFCBANK", "percent": 30}]  # fmt: skip


@pytest.fixture
def web(settings):
    made = Database(settings.app_url)
    made.open()
    yield made
    made.close()


def _claude() -> Fake:
    return Fake(Reply(text="{}", data={"objections": [{"about": ["F1"], "text": "Think."}]}))


def _yes_to_all(db, web, founder, run, data, *, no_to: str = "") -> dict:
    for _ in range(6):
        if run["status"] != "paused":
            break
        for asked in waiting(db, founder):
            approvals.decide(web, founder, asked["id"], asked["action"].split(":")[-1] != no_to)
        run = flow_on(db, founder, run["id"], data=data, claude=_claude())
    return run


def test_all_workflows_of_this_part_fit_their_capabilities() -> None:
    mine = {n: w for n, w in ready().items() if n.startswith(("portfolio-", "report-"))}
    assert len(mine) >= 5
    for workflow in mine.values():
        assert workflow.check() == []
        workflow.read_inputs(workflow.example)


def test_build_save_and_preview_with_one_yes(db, founder, web, owner) -> None:
    data = market()
    saved(db, web, founder, data=data, holdings=HELD, cash=20000)
    run = flow(db, founder, "portfolio-build", BUILD, data=data, claude=_claude())
    assert run["status"] == "paused", run["reason"]
    assert len(waiting(db, founder)) == 1

    done = _yes_to_all(db, web, founder, run, data)

    assert done["status"] == "done" and done["result"]["payload"], done["reason"]
    made = parts(done)
    assert versions(owner)[-1]["content"] == made["build"]["data"]["plans"][0]["draft"]
    assert made["preview"]["data"]["ready"] is True
    wanted = {(o["symbol"], o["quantity"]) for o in made["build"]["data"]["plans"][0]["orders"]}
    assert {(o["symbol"], o["quantity"]) for o in made["preview"]["data"]["orders"]} == wanted


@pytest.mark.parametrize("before", [True, False])
def test_build_goes_on_after_a_stop_at_any_step(
    db, founder, web, owner, monkeypatch, before
) -> None:  # fmt: skip
    data = market()
    saved(db, web, founder, data=data, holdings=HELD, cash=20000)
    whole = _yes_to_all(db, web, founder,
                        flow(db, founder, "portfolio-build", {**BUILD, "name": "Whole"},
                             data=data, claude=_claude()), data)  # fmt: skip
    count, real = len(whole["steps"]), Run._save
    first = next(v["content"]["rows"] for v in versions(owner) if v["name"] == "Whole")
    for number in range(1, count + 1):
        name = f"P{number}"
        stop_at(monkeypatch, number, before=before)
        run_id = None
        for _ in range(8):
            try:
                run = flow_on(db, founder, run_id, data=data, claude=_claude()) if run_id else flow(
                    db, founder, "portfolio-build", {**BUILD, "name": name}, data=data,
                    claude=_claude())  # fmt: skip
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
        monkeypatch.setattr(Run, "_save", real)
        assert run["status"] == "done" and run["result"]["payload"], (number, run["reason"])
        kept = [v for v in versions(owner) if v["name"] == name]
        assert [v["version"] for v in kept] == [1] and kept[0]["content"]["rows"] == first
        assert len({s["key"] for s in run["steps"]}) == len(run["steps"]) == count


def test_no_drift_saves_nothing(db, founder, web, owner) -> None:
    data = market()
    saved(db, web, founder, data=data, holdings=HELD, targets=TARGETS)
    run = flow(db, founder, "portfolio-rebalance", {"band": 90}, data=data)
    assert run["status"] == "done" and len(versions(owner)) == 1


def test_drift_saves_a_plan_after_a_yes(db, founder, web, owner) -> None:
    data = market()
    saved(db, web, founder, data=data, holdings=HELD, targets=TARGETS)
    run = flow(db, founder, "portfolio-rebalance", {"band": 1}, data=data, claude=_claude())
    done = _yes_to_all(db, web, founder, run, data)
    assert done["status"] == "done", done["reason"]
    assert [v["name"] for v in versions(owner)] == ["Main", "Rebalance plan"]


def test_the_weekly_look_stops_at_the_gate_and_goes_on_with_a_yes(db, founder, web) -> None:
    data = market()
    saved(db, web, founder, data=data, holdings=HELD, targets=TARGETS)
    run = flow(
        db, founder, "portfolio-weekly", {"decision": "No change"}, data=data, claude=_claude()
    )
    assert run["status"] == "paused"
    assert "not proved to agree" in waiting(db, founder)[0]["says"]
    done = _yes_to_all(db, web, founder, run, data)
    assert done["status"] == "done", done["reason"]
    assert {"collect", "reconcile", "health", "ideas", "drift", "note"} <= parts(done).keys()
    # Without trades there is no return, and the review says so.
    assert any(x.startswith("returns") for x in done["result"]["payload"]["left_out"])


def test_a_no_at_the_gate_ends_the_review(db, founder, web) -> None:
    saved(db, web, founder, holdings=HELD)
    data = market()
    run = flow(db, founder, "portfolio-weekly", {"decision": "No change"}, data=data)
    done = _yes_to_all(db, web, founder, run, data, no_to="gate")
    assert "you said no" in done["reason"] and "health" not in parts(done)


def test_the_holdings_review_needs_no_model(db, founder, web) -> None:
    data = market()
    saved(db, web, founder, data=data, holdings=HELD)
    run = flow(db, founder, "portfolio-holdings-review", {}, data=data)
    assert run["status"] == "done" and parts(run).keys() == {"rows", "health", "hidden"}
