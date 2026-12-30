"""The summary of a day, and the ready workflows that end in a report."""

from __future__ import annotations

import json
from datetime import date, timedelta

import pytest

from finbuzz.core.db import Database
from finbuzz.files import store
from finbuzz.services.reports.verify import check
from finbuzz.workflows.library import ready

from . import file_samples as make
from .fakes import Fake
from .portfolio_help import (
    TYPED,
    Stopped,
    facts,
    flow,
    flow_on,
    market,
    parts,
    payload,
    saved,
    stop_at,
    table,
)
from .service_help import run_capability
from .test_portfolio_files import STATEMENT
from .test_risk_gate import not_corrected

TIGHT = [{"what": "one_holding", "most": 30}]


@pytest.fixture
def web(settings):
    store.use(settings.finbuzz_data_dir)
    made = Database(settings.app_url)
    made.open()
    yield made
    made.close()


def _daily(db, user, data, **given) -> dict:
    return run_capability(db, user, "report.daily", given, data=data)


def test_the_day_shows_the_change_in_money_and_the_broken_limit(db, web, founder) -> None:
    data = market()
    saved(db, web, founder, data=data, holdings=TYPED, limits=TIGHT)
    saved(db, web, founder, "Mother", data=data, holdings=[{"symbol": "ITC", "quantity": 10}])
    run = _daily(db, founder, data)

    rows = {r[0]: r for r in table(run, "Your portfolios today")}
    bars = {s: data.bars(s, date.today() - timedelta(20)).rows for s in ("INFY", "HDFCBANK")}
    wanted = sum(q * (bars[s][-1].close - bars[s][-2].close)
                 for s, q in (("INFY", 10), ("HDFCBANK", 20)))  # fmt: skip
    assert float(rows["Main"][2]) == pytest.approx(wanted, abs=0.02)
    assert rows["Main"][4] == 1 and rows["Mother"][4] == 0
    said = table(run, "In words")
    assert {r[0] for r in said} == {"Main", "Mother"} and len(said) == 4
    assert {tuple(r[:2]) for r in table(run, "Where each figure comes from")} == {
        ("Main", 1), ("Main", 2), ("Mother", 1), ("Mother", 2)}  # fmt: skip
    assert facts(run)["Portfolios with a broken limit"] == 1
    assert len(table(run, "Largest moves")) == 3
    assert run["result"]["status"] == "ok"


def test_the_day_names_questions_and_failed_work(db, web, founder) -> None:
    data = market()
    saved(db, web, founder, data=data, holdings=TYPED)
    waits = run_capability(db, founder, "portfolio.save", {"name": "New", "holdings": TYPED},
                           data=data)  # fmt: skip
    assert waits["status"] == "paused"
    run = _daily(db, founder, data)

    assert facts(run)["Waits for your yes"] == 1
    assert "Save New" in table(run, "Questions")[0][0]
    assert facts(run)["Runs of the last day"] == 2


def test_what_waits_or_failed_keeps_the_privacy_of_its_file(db, web, founder) -> None:
    """A question names holdings of a statement that no model may see. So does a reason."""
    data = market()
    saved(db, web, founder, data=data, holdings=TYPED)
    clean = _daily(db, founder, data)
    assert all(s["rights"]["ai_process"] for s in _yours(clean))

    file = store.save(db, founder, "made-up.csv", make.csv(STATEMENT))
    run_capability(db, founder, "portfolio.save", {"name": "New", "file": str(file.id)}, data=data)
    groq = Fake("{}")
    run = flow(db, founder, "report-daily", {"languages": ["en", "hi"]}, data=data, groq=groq)
    assert run["status"] == "done", run["reason"]
    assert "Nobody" in str(run["result"]) or "INFY" in str(run["result"])
    assert file.sha256 in {s["hash"] for s in run["result"]["sources"]}
    assert not all(s["rights"]["ai_process"] for s in _yours(run))
    assert not groq.seen


def test_the_reason_of_failed_work_never_goes_to_a_model(db, web, founder) -> None:
    data = market()
    saved(db, web, founder, data=data, holdings=TYPED)
    other = run_capability(db, founder, "portfolio.list", {}, data=data)
    with db.space(founder.tenant_id) as conn:
        conn.execute("UPDATE runs SET status = 'failed', reason = 'no price for Grandma Textiles' "
                     "WHERE id = %s", (other["id"],))  # fmt: skip
    run = _daily(db, founder, data)
    assert "Grandma" in str(table(run, "Failed or stopped"))
    assert not all(s["rights"]["ai_process"] for s in _yours(run))


def _yours(run: dict) -> list[dict]:
    return [s for s in run["result"]["sources"] if s["provider"] == "you"]


def test_a_price_that_may_miss_a_split_gives_no_change(db, web, founder) -> None:
    data = market()
    saved(db, web, founder, data=data, holdings=TYPED)
    run = _daily(db, founder, not_corrected(data, "INFY"))

    assert table(run, "Your portfolios today")[0][2] is None
    assert run["result"]["status"] == "partial"


def test_without_a_portfolio_there_is_no_day(db, web, founder) -> None:
    assert "no saved portfolio" in _daily(db, founder, market())["reason"]


def _proof(db, user, run: dict) -> tuple[dict, dict]:
    files = {f["name"]: store.read(db, user.tenant_id, f["id"]).content
             for f in parts(run)["report"]["data"]["files"]}  # fmt: skip
    (name,) = [n for n in files if n.endswith("proof.json")]
    return json.loads(files.pop(name)), files


def test_the_daily_workflow_ends_in_a_report(db, web, founder) -> None:
    data = market()
    saved(db, web, founder, data=data, holdings=TYPED)
    run = flow(db, founder, "report-daily", {}, data=data)

    assert (run["status"], run["reason"]) == ("done", "")
    record, files = _proof(db, founder, run)
    assert check(record, files) == []
    assert record["run"]["steps_covered"] == ["day"]


@pytest.mark.parametrize("before", [True, False])
def test_a_report_workflow_stopped_anywhere_makes_each_file_once(
    db, web, founder, owner, before
) -> None:
    data = market()
    saved(db, web, founder, data=data, holdings=TYPED, limits=TIGHT)
    whole = flow(db, founder, "report-portfolio", {"languages": ["en"]}, data=data)
    assert whole["status"] == "done", whole["reason"]
    count = len(whole["steps"])
    assert count > 5

    # The last steps are the ones that write files. Those before them are tested with the others.
    for number in range(count - 3, count + 1):
        owner.execute("DELETE FROM files")
        with pytest.MonkeyPatch.context() as patch:
            stop_at(patch, number, before=before)
            with pytest.raises(Stopped):
                flow(db, founder, "report-portfolio", {"languages": ["en"]}, data=data)
        run = flow_on(db, founder, _newest(owner), data=data)
        assert run["status"] == "done", run["reason"]
        record, files = _proof(db, founder, run)
        assert check(record, files) == []
        assert owner.execute("SELECT count(*) FROM files").fetchone()[0] == 3
        # The finished run is compared with a report that was made while it was still at work.
        proof = parts(run)["report"]["data"]["proof"]
        done = run_capability(db, founder, "report.verify", {"proof": proof}, data=data)
        assert payload(done)["data"]["fits"], payload(done)["tables"]


def _newest(owner):
    run_id = owner.execute(
        "SELECT id FROM runs WHERE kind = 'workflow' ORDER BY created_at DESC LIMIT 1"
    ).fetchone()[0]
    owner.execute("UPDATE runs SET status = 'queued' WHERE id = %s", (run_id,))
    return run_id


def test_a_step_that_was_skipped_is_named_in_the_report(db, web, founder) -> None:
    data = market()
    saved(db, web, founder, data=data, holdings=TYPED)
    run = flow(db, founder, "report-portfolio", {"languages": ["en"]}, data=data)
    record, files = _proof(db, founder, run)

    (left,) = record["checks"]["left_out"]
    assert left.startswith("returns: a return needs your dated trades")
    assert (record["checks"]["status"], record["checks"]["reason_code"]) == (
        "partial", "steps_left_out",
    )  # fmt: skip
    page = next(c.decode() for n, c in files.items() if n.endswith("html"))
    assert "Left out" in page and "a return needs your dated trades" in page
    proof = parts(run)["report"]["data"]["proof"]
    done = run_capability(db, founder, "report.verify", {"proof": proof}, data=data)
    assert payload(done)["data"]["fits"], payload(done)["tables"]


def test_the_report_workflows_fit() -> None:
    mine = [w for n, w in ready().items() if n.startswith("report-")]
    assert len(mine) == 2
    for workflow in mine:
        assert workflow.check() == []
        workflow.read_inputs(workflow.example)


def test_a_yes_of_a_run_is_in_its_proof(db, web, founder) -> None:
    done = saved(db, web, founder, holdings=TYPED)
    made = run_capability(db, founder, "report.make",
                          {"run": str(done["id"]), "languages": ["en"], "pdf": False},
                          data=market())  # fmt: skip
    proof = store.read(db, founder.tenant_id, payload(made)["data"]["proof"]).content
    (asked,) = json.loads(proof)["approvals"]
    assert asked["action"] == "portfolio.save" and asked["status"] == "used"
