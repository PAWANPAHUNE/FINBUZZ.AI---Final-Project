"""One page with everything about a strategy, and a file from which another person gets the same."""

from __future__ import annotations

import re
from datetime import date

import pytest

from finbuzz.core.contracts import Rights
from finbuzz.files import store as files
from finbuzz.harness import runs
from finbuzz.harness.engine import advance
from finbuzz.quant import spec, store
from finbuzz.web import leads
from finbuzz.workflows import engine as flow
from finbuzz.workflows.library import ready

from .conftest import member
from .fakes import Fake
from .quant_help import rules_of
from .service_help import decide, go_on, run_capability
from .test_backtest_robust_service import NAME, checked, look, told, tries
from .test_backtest_service import DAYS, RULES, asked, backtested, fact, market, rows_in, table


def evidence(db, user, **given) -> dict:
    return run_capability(db, user, "backtest.evidence", given or {"name": NAME})


@pytest.fixture
def done(db, founder) -> dict:
    return backtested(db, founder)


def test_a_strategy_without_a_check_says_what_to_do(db, founder, done) -> None:
    run = evidence(db, founder)
    assert "Not checked yet" in told(run)["headline"] and fact(run, "In one word") == \
        "Not checked yet"  # fmt: skip
    [row] = table(run, "Every try")
    assert row[2] == "backtest" and row[0] == told(done)["data"]["try_id"]
    with db.space(founder.tenant_id) as conn:
        store.save_version(conn, "Only saved", rules_of(id="other", title="Other"), "you")
    alone = evidence(db, founder, name="Only saved")
    assert "It was not tested yet" in told(alone)["headline"] and not table(alone, "Every try")
    lost = evidence(db, founder, name="Nothing of mine")
    assert lost["result"]["status"] == "missing"


def test_everything_is_on_one_page_also_what_failed(db, settings, founder, done) -> None:
    checked(db, founder)
    other = spec.build(spec.plain(RULES) | {"enter": "close > sma(close, 30)"})
    backtested(db, founder, asked(other))
    waiting = look(db, founder)
    decide(settings, db, founder, waiting)
    go_on(db, founder, waiting["id"], data=market())
    run = evidence(db, founder)
    versions = table(run, "Versions, and why")
    assert [(r[0], r[3], r[4]) for r in versions] == [(2, 1, "Not checked yet"),
                                                      (1, 1, "Not enough")]  # fmt: skip
    assert "trades were finished" in versions[1][5] or "shorter than 2 years" in versions[1][5]
    listed = table(run, "Every try")
    assert [r[0] for r in listed] == [t["id"] for t in reversed(tries(db, founder))]
    whats = {r[2] for r in listed}
    assert whats == {"backtest", "other numbers, in the walk", "other numbers",
                     "days not learned from", "look at the unseen days"}  # fmt: skip
    assert table(run, "The unseen days")[0][0] == "first look"
    assert fact(run, "Tries in all") == len(listed)
    checked(db, founder)
    later = evidence(db, founder)
    assert table(later, "What was checked") and "chance of luck" in told(later)["headline"]


def test_the_word_is_worked_out_again_after_more_tries(db, founder, done) -> None:
    first = told(checked(db, founder))["data"]
    before = told(evidence(db, founder))["data"]
    assert before["chance"] == pytest.approx(first["chance"], abs=1e-12)
    assert (before["mark"], before["reasons"]) == (first["mark"], first["reasons"])
    for n in range(12):
        rules = rules_of(id=f"other-{n}", title=f"Other {n}", enter=f"close > sma(close, {n + 5})",
                         universe={"index": "NIFTY50"})  # fmt: skip
        backtested(db, founder, asked(rules))
    after = told(evidence(db, founder))["data"]
    assert after["tries"] == before["tries"] + 12 and after["chance"] > before["chance"]
    assert after["of_family"] == before["of_family"]


def test_a_bad_word_is_not_covered_by_a_check_of_other_days(db, founder, done) -> None:
    first = told(checked(db, founder))["data"]
    kinder = backtested(db, founder, asked(start=DAYS[200], end=DAYS[640]))
    second = told(checked(db, founder, run=kinder["id"]))["data"]
    run = evidence(db, founder)
    lines = [(r[0], r[6]) for r in table(run, "Versions, and why")]
    assert lines == [(1, second["try_id"]), (1, first["try_id"])]
    assert first["try_id"] != second["try_id"]


def test_a_look_that_could_not_be_kept_is_still_a_look(db, settings, founder, done) -> None:
    fake = market(rights=Rights(display_owner=True, derive=True, ai_process=True))
    waiting = look(db, founder, fake)
    decide(settings, db, founder, waiting)
    go_on(db, founder, waiting["id"], data=fake)
    run = evidence(db, founder)
    assert fact(run, "Unseen days") == "looked at" and told(run)["data"]["looked"] is True


def test_looking_changes_nothing_and_fills_no_store(db, founder, done) -> None:
    checked(db, founder)
    ids = {told(evidence(db, founder))["files"][0] for _ in range(3)}
    count = rows_in(db, founder, "quant_tries"), rows_in(db, founder, "files")
    evidence(db, founder)
    assert len(ids) == 1
    assert (rows_in(db, founder, "quant_tries"), rows_in(db, founder, "files")) == count


@pytest.mark.parametrize("later", ["", "days", "money"])
def test_another_person_gets_the_same_test_from_the_file(
    db, settings, owner, founder, done, later
) -> None:  # fmt: skip
    """Imported in an empty space and tested as the file says: the same days, the same money."""
    if later:  # The newest test is over other days than the first one, or with other money.
        other = {"start": DAYS[200], "end": DAYS[640]} if later == "days" else {"cash": 50_000}
        done = backtested(db, founder, asked(**other))
    [file] = told(evidence(db, founder))["files"]
    text = files.read(db, founder.tenant_id, file).content.decode()
    ravi = member(settings, owner, "ravi@example.com")
    taken = run_capability(db, ravi, "strategy.import", {"text": text})
    assert taken["status"] == "done" and told(taken)["data"]["digest_fits"], taken["reason"]
    steps = re.findall(r"first day (\S+), last day (\S+), money (\S+)", text)
    assert len(steps) == 1 + bool(later)
    for start, end, cash in steps:
        run = backtested(db, ravi, {"strategy": NAME, "start": date.fromisoformat(start),
                                    "end": date.fromisoformat(end), "cash": cash})  # fmt: skip
    mine, theirs = told(done), told(run)
    assert mine["data"]["summary"] == theirs["data"]["summary"]
    assert mine["data"]["held_back"] == theirs["data"]["held_back"]
    assert mine["charts"] == theirs["charts"]


def test_nobody_reads_the_evidence_of_another_user(db, settings, owner, founder, done) -> None:
    ravi = member(settings, owner, "ravi@example.com")
    for given in ({"name": NAME}, {"run": done["id"]}):
        run = evidence(db, ravi, **given)
        assert run["result"]["status"] == "missing" and not run["result"].get("payload")


def test_it_is_found_from_the_page_of_a_backtest_and_closed_to_models(db, founder, done) -> None:
    run = evidence(db, founder, run=done["id"])
    assert told(run)["data"]["name"] == NAME
    assert not all(s["rights"]["ai_process"] for s in run["result"]["sources"])


# The way there


def test_a_backtest_leads_to_its_checks_by_links_that_carry_only_an_id(db, founder, done) -> None:
    links = [(n["text"], n["where"]) for n in leads.after(done)]
    assert links[:4] == [
        ("Is it more than luck?", f"/capabilities/backtest.robust?run={done['id']}"),
        ("Look at the unseen days", f"/capabilities/backtest.unseen?run={done['id']}"),
        ("Score this backtest", f"/capabilities/backtest.expert?run={done['id']}"),
        ("Evidence for this strategy", f"/capabilities/backtest.evidence?run={done['id']}"),
    ]
    after = [n["text"] for n in leads.after(checked(db, founder))]
    assert "Is it more than luck?" not in after and "Look at the unseen days" in after


def test_the_ready_workflow_tests_checks_and_reports(db, founder) -> None:
    fake, given = market(), {k: str(v) for k, v in asked().items()}
    run_id = flow.start(db, founder, ready()["backtest-robust"], given | {"cash": 1_000_000})
    advance(db, founder.tenant_id, run_id, {"groq": Fake("none"), "claude": Fake("none")},
            lambda run: flow.carry(run, fake))  # fmt: skip
    run = runs.read(db, founder, run_id)
    assert run["status"] == "done", run["reason"]
    assert "Not enough" in told(run)["headline"] and rows_in(db, founder, "files") >= 4
    assert "chance of luck" in told(run_capability(
        db, founder, "backtest.robust", {"run": run_id}, data=market()))["headline"]  # fmt: skip
