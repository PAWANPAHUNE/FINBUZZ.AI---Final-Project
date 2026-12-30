""" "Is it more than luck?" and "Look at the unseen days", from the form to what is saved."""

from __future__ import annotations

import csv
import io
from datetime import date

import numpy as np
import pytest
from pydantic import ValidationError

from finbuzz.core.contracts import Rights
from finbuzz.files import store as files
from finbuzz.harness import runs
from finbuzz.quant import spec, store
from finbuzz.quant.robust import luck, unseen
from finbuzz.services import run as service_run
from finbuzz.services.backtest import robust_shown as page
from finbuzz.services.registry import get

from .conftest import member
from .fake_data import FakeData
from .service_help import decide, go_on, run_capability
from .test_backtest_service import (
    DAYS,
    END,
    RULES,
    START,
    asked,
    backtested,
    fact,
    market,
    rows_in,
    table,
)

NAME = "Above the average"


def checked(db, user, data: FakeData | None = None, **given) -> dict:
    given = given or {"strategy": NAME}
    run = run_capability(db, user, "backtest.robust", given, data=data or market())
    return run


def told(run: dict) -> dict:
    assert run["result"].get("payload"), run["reason"]
    return run["result"]["payload"]


def tries(db, user) -> list[dict]:
    with db.space(user.tenant_id) as conn:
        return conn.execute("SELECT * FROM quant_tries ORDER BY id").fetchall()


@pytest.fixture
def done(db, founder) -> dict:
    return backtested(db, founder)


@pytest.fixture
def check(db, founder, done) -> dict:
    return checked(db, founder, run=done["id"])


# The check


def test_the_yearly_figure_of_the_test_itself_is_the_one_the_test_said(done, check) -> None:
    """One run has one yearly figure, whichever page it stands on."""
    test = {f["label"]: f["value"] for f in told(done)["facts"]}
    tables = {t["title"]: t for t in told(check)["tables"]}
    for title in ("Twice the costs", "Other numbers, one at a time"):
        columns = tables[title]["columns"]
        as_tested = tables[title]["rows"][0]
        assert as_tested[columns.index("Change a year")] == test["Change a year"], title


def test_a_person_sees_every_part_and_one_word(db, founder, done, check) -> None:
    page = told(check)
    assert page["headline"].startswith(f"{NAME}, version 1: Not enough, there is too little")
    assert "The chance of luck is" in page["headline"] and " tries" in page["headline"]
    assert len(table(check, "Numbers chosen on the days before")) == 5
    assert [r[0] for r in table(check, "Twice the costs")] == [
        "as tested", "charges and slippage doubled"]  # fmt: skip
    nudged = table(check, "Other numbers")
    assert nudged[0][0] == "as tested" and {r[1] for r in nudged[1:]} == {
        "-20%", "-10%", "+10%", "+20%"}  # fmt: skip
    assert {r[0] for r in nudged[1:]} == {"50 days of sma", "20 days of change"}
    assert len(table(check, "Kinds of market")) == 3 and len(table(check, "Begun on")) == 12
    assert len(table(check, "What was checked")) == 6
    how = next(f["how"] for f in page["facts"] if f["label"] == "Chance of luck")
    assert "deflated Sharpe ratio (Bailey and Lopez de Prado)" in how
    assert fact(check, "Finished trades") == fact(done, "Finished trades")
    assert not any("corrected by their source" in n for n in page["notes"])


def test_the_test_itself_is_the_same_as_before(done, check) -> None:
    then = told(done)["data"]["summary"]
    row = table(check, "Twice the costs")[0]
    assert row[1] == pytest.approx(100 * then["change"], abs=0.006)
    assert fact(check, "Sharpe ratio") == pytest.approx(then["sharpe"], abs=0.006)
    assert table(check, "Twice the costs")[1][1] < row[1]


def test_every_other_set_of_numbers_counts_once(db, founder, done, check) -> None:
    held = tries(db, founder)
    kinds = [t["kind"] for t in held]
    # Two numbers: 9 sets, less the test itself. Each moved by 10% to both sides; 20% is there.
    assert kinds.count("test") == 1 and kinds.count("walk") == 8 + 1 and kinds.count("tune") == 4
    assert fact(check, "Tries in all") == len(held) == fact(check, "Tries of this strategy")
    again = checked(db, founder)
    assert len(tries(db, founder)) == len(held)
    a, b = told(check), told(again)
    assert (a["data"]["chance"], a["tables"][:6]) == (b["data"]["chance"], b["tables"][:6])
    assert {t["family"] for t in held} == {RULES.id}
    assert all(t["end_day"] < date.fromisoformat(told(done)["data"]["held_back"][0]) for t in held)


def test_twelve_more_variations_make_luck_likelier(db, founder, check) -> None:
    plain = spec.plain(RULES)
    for n in range(12):
        backtested(db, founder, asked(spec.build(
            plain | {"enter": f"close > sma(close, {10 + 6 * n})"})))  # fmt: skip
    first = told(check)["data"]
    later = told(checked(db, founder, try_id=first["try_id"]))["data"]
    assert later["tries"] == first["tries"] + 12 and later["chance"] > first["chance"]


def test_the_file_holds_what_the_figures_are_made_of(db, founder, check) -> None:
    page = told(check)
    held = files.read(db, founder.tenant_id, page["data"]["files"]["check"])
    rows = list(csv.DictReader(io.StringIO(held.content.decode())))
    line, average = (np.array([float(r[c]) for r in rows[1:]]) for c in ("change", "average share"))
    assert np.prod(1 + line) - 1 == pytest.approx(page["data"]["parts"]["change"], abs=1e-7)
    ratios = tuple(t["summary"][store.SHARPE] for t in tries(db, founder))
    by_hand = luck.measure(line, luck.Tries(ratios, len(ratios)), average=average)
    assert by_hand.chance == pytest.approx(page["data"]["chance"], abs=1e-6)
    walked = [float(r["days not learned from"]) for r in rows if r["days not learned from"]]
    assert np.prod(1 + np.array(walked)) - 1 == pytest.approx(
        page["data"]["parts"]["walked"][0], abs=1e-7)  # fmt: skip


def test_what_can_be_named(db, founder, done, check) -> None:
    number = told(done)["data"]["try_id"]
    for given in ({"try_id": number}, {"run": check["id"]}):  # Also from the page of a check.
        assert told(checked(db, founder, **given))["data"]["try_id"] == number
    takes = get("backtest.robust").takes
    for wrong in ({}, {"strategy": NAME, "try_id": number}):
        with pytest.raises(ValidationError, match="name one test"):
            takes.model_validate(wrong)
    with db.space(founder.tenant_id) as conn:
        store.save_version(conn, NAME, spec.with_params(
            spec.build(spec.plain(RULES) | {"params": {"n": 30}, "enter": "close > sma(close, n)"}),
            n=31), "you")  # fmt: skip
    lost = checked(db, founder)
    assert lost["result"]["status"] == "missing" and "version 2, the newest" in lost["reason"]
    walks = next(t["id"] for t in tries(db, founder) if t["kind"] == "walk")
    assert "no finished backtest" in checked(db, founder, try_id=walks)["reason"]


def test_nobody_checks_or_looks_at_the_test_of_another_user(
    db, settings, owner, founder, done
) -> None:  # fmt: skip
    ravi = member(settings, owner, "ravi@example.com")
    number = told(done)["data"]["try_id"]
    for name in ("backtest.robust", "backtest.unseen"):
        for given in ({"strategy": NAME}, {"try_id": number}, {"run": done["id"]}):
            run = run_capability(db, ravi, name, given, data=market())
            assert run["result"]["status"] == "missing" and not run["result"].get("payload")
    assert rows_in(db, ravi, "quant_tries") == 0 and len(tries(db, founder)) == 1


def test_a_check_that_was_stopped_counts_nothing_twice(db, founder, done, monkeypatch) -> None:
    real, calls = page.answer, []

    def stops(*given):
        calls.append(1)
        if len(calls) == 1:
            raise SystemExit("the computer stopped")
        return real(*given)

    monkeypatch.setattr(page, "answer", stops)
    run_id = service_run.start(db, founder, "backtest.robust", {"strategy": NAME})
    with pytest.raises(SystemExit):
        go_on(db, founder, run_id, data=market())
    before = len(tries(db, founder))
    done_ = go_on(db, founder, run_id, data=market())
    assert done_["status"] == "done" and len(tries(db, founder)) == before == 14
    assert rows_in(db, founder, "files") == 4  # Three of the backtest, one of the check.


def test_prices_that_were_corrected_since_are_told(db, founder, done) -> None:
    fake = market()
    for share in ("DOG", "BEE", "CAT"):
        for day in range(300, 560, 20):
            fake.dividend(share, DAYS[day], 4)
    page = told(checked(db, founder, fake))
    assert "corrected by their source after this backtest" in page["notes"][1]


def test_terms_that_forbid_it_are_kept(db, founder, done) -> None:
    refused = checked(db, founder, market(rights=Rights(store=True, display_owner=True)))
    assert refused["result"]["reason_code"] == "right_missing:derive"
    assert len(tries(db, founder)) == 1
    open_only = market(rights=Rights(display_owner=True, derive=True, ai_process=True))
    run = checked(db, founder, open_only)
    held = tries(db, founder)
    assert len(held) == 14 and all(t["summary"] == {store.SHARPE: None} for t in held[1:])
    assert not told(run)["files"] and not table(run, "Files")


def test_a_short_test_says_why_there_was_no_walk(db, founder) -> None:
    backtested(db, founder, asked(start=DAYS[250], end=DAYS[500]))
    backtested(db, founder, asked(start=DAYS[330], end=DAYS[430]))
    page = told(checked(db, founder))
    assert any("not chosen again on earlier days: 101 trading days are too few" in n
               for n in page["notes"])  # fmt: skip
    assert page["data"]["mark"] == "not_enough"


# The unseen days


def look(db, user, data: FakeData | None = None, **given) -> dict:
    return run_capability(db, user, "backtest.unseen", given or {"strategy": NAME},
                          data=data or market())  # fmt: skip


@pytest.fixture
def waiting(db, founder, done) -> dict:
    return look(db, founder)


def test_a_person_is_asked_before_any_unseen_price_is_read(db, founder, done) -> None:
    fake, read = market(), []
    real = fake.many_bars
    fake.many_bars = lambda *a, **m: read.append(a[2]) or real(*a, **m)
    run = look(db, founder, fake)
    assert run["status"] == "paused" and read == []
    with db.space(founder.tenant_id) as conn:
        [asks] = conn.execute("SELECT says FROM approvals").fetchall()
    assert asks["says"].startswith("This can be looked at once.")
    assert asks["says"].endswith("Look now?") and "Save it" not in asks["says"]


def test_the_first_look_counts_and_every_later_one_is_marked(
    db, settings, founder, done, waiting
) -> None:  # fmt: skip
    decide(settings, db, founder, waiting)
    first = go_on(db, founder, waiting["id"], data=market())
    begin, end = told(done)["data"]["held_back"]
    data = told(first)["data"]
    assert told(first)["headline"].startswith("First look: ")
    assert (data["start"], data["end"], data["first_look"]) == (begin, end, True)
    assert data["promised"][0] < data["promised"][1]
    second = look(db, founder)
    assert second["status"] == "done" and told(second)["headline"].startswith("Seen before: ")
    again = told(second)["data"]
    assert again["first_look"] is False
    assert {**again, "first_look": True} == data
    assert [t["kind"] for t in tries(db, founder)] == ["test", "holdout"]
    assert rows_in(db, founder, "quant_holdout_looks") == 1


def test_a_look_with_missing_shares_stays_partial_when_seen_again(
    db, settings, founder, done
) -> None:  # fmt: skip
    fake = market()
    fake._rows["IN", "CAT"] = []
    waiting = look(db, founder, fake)
    decide(settings, db, founder, waiting)
    for run in (go_on(db, founder, waiting["id"], data=fake), look(db, founder)):
        assert run["result"]["status"] == "partial"
        assert any("Not in it: CAT" in n for n in told(run)["notes"])


def test_a_new_version_gets_no_fresh_look(db, settings, founder, done, waiting) -> None:
    decide(settings, db, founder, waiting)
    go_on(db, founder, waiting["id"], data=market())
    for changed in ({"enter": "close > sma(close, 40)"}, {"title": "New name", "id": "new-one"}):
        made = backtested(db, founder, asked(spec.build(spec.plain(RULES) | changed)))
        run = look(db, founder, run=made["id"])
        assert run["status"] == "done", run["reason"]
        assert told(run)["data"]["first_look"] is False
        assert "Seen before" in told(run)["notes"][0]


def test_a_no_leaves_the_days_unseen(db, settings, founder, done, waiting) -> None:
    decide(settings, db, founder, waiting, yes=False)
    run = go_on(db, founder, waiting["id"], data=market())
    assert run["result"]["reason_code"] == "not_approved"
    assert "the unseen days were not looked at: you said no" in run["reason"]
    assert [t["kind"] for t in tries(db, founder)] == ["test"]
    assert look(db, founder)["status"] == "paused"


def test_a_look_that_was_stopped_is_still_the_first(
    db, settings, founder, done, waiting, monkeypatch
) -> None:  # fmt: skip
    """The computer stops after the look is written down and before the answer is."""
    decide(settings, db, founder, waiting)
    real, calls = page.look_answer, []

    def stops(*given):
        calls.append(1)
        if len(calls) == 1:
            raise SystemExit("the computer stopped")
        return real(*given)

    monkeypatch.setattr(page, "look_answer", stops)
    with pytest.raises(SystemExit):
        go_on(db, founder, waiting["id"], data=market())
    run = go_on(db, founder, waiting["id"], data=market())
    assert told(run)["data"]["first_look"] is True


def test_the_word_takes_the_first_look_into_account(db, settings, founder, done, waiting) -> None:
    decide(settings, db, founder, waiting)
    first = told(go_on(db, founder, waiting["id"], data=market()))["data"]
    page = told(checked(db, founder))
    assert page["data"]["parts"]["unseen"] == [True, first["ahead"], first["as_promised"]]
    assert any(t["title"] == "The unseen days" for t in page["tables"])


def test_a_changed_version_cannot_forget_the_look_of_an_older_one(
    db, settings, founder, done, waiting
) -> None:  # fmt: skip
    decide(settings, db, founder, waiting)
    go_on(db, founder, waiting["id"], data=market())
    changed = spec.build(spec.plain(RULES) | {"enter": "close > sma(close, 21)"})
    made = backtested(db, founder, asked(changed))
    run = checked(db, founder, run=made["id"])
    assert told(run)["data"]["parts"]["unseen"] == [False, None, None]
    [row] = [r for r in table(run, "What was checked") if r[0] == "The unseen days"]
    assert row[1] == "not known" and "known already" in row[2]
    assert table(run, "The unseen days")[0][0] == "first look"


def test_a_copy_with_a_new_id_and_another_number_gets_no_fresh_look(
    db, settings, founder, done, waiting
) -> None:  # fmt: skip
    decide(settings, db, founder, waiting)
    go_on(db, founder, waiting["id"], data=market())
    more = {"enter": "close > sma(close, 21)", "id": "all-new", "title": "All new"}
    made = backtested(db, founder, asked(spec.build(spec.plain(RULES) | more)))
    assert told(made)["data"]["name"] == "All new"
    for _ in range(2):
        run = look(db, founder, run=made["id"])
        assert run["status"] == "done" and told(run)["data"]["first_look"] is False


def test_other_rules_over_the_same_days_are_told_before_the_look(
    db, settings, founder, done, waiting
) -> None:  # fmt: skip
    decide(settings, db, founder, waiting)
    go_on(db, founder, waiting["id"], data=market())
    more = {"enter": "rsi(close, 5) < 45", "id": "all-new", "title": "All new"}
    made = backtested(db, founder, asked(spec.build(spec.plain(RULES) | more)))
    run = look(db, founder, run=made["id"])
    assert run["status"] == "paused" and run["reason"].startswith("Not looked yet")
    with db.space(founder.tenant_id) as conn:
        says = conn.execute("SELECT says FROM approvals ORDER BY asked_at DESC").fetchone()
    assert "Other strategies of yours have used some of these days" in says["says"]
    decide(settings, db, founder, run)
    seen = told(go_on(db, founder, run["id"], data=market()))
    assert seen["data"]["first_look"] and seen["data"]["others"]
    assert any("this look proves less" in n for n in seen["notes"])


def test_only_the_days_that_are_held_back_can_be_looked_at(db, founder, done) -> None:
    from .quant_help import no_charges, prices, walk

    data = told(done)["data"]
    with db.space(founder.tenant_id) as conn:
        version, strategy = store.read_version(conn, data["version_id"])
        with pytest.raises(ValueError, match="not the days that are held back"):
            unseen.look(None, conn, version["strategy_id"], version["id"], strategy,
                        prices({"ONE": walk(1, 80)}), no_charges, 1000)  # fmt: skip


def test_no_model_sees_any_of_it(db, founder, done, check) -> None:
    from .fake_data import LOCAL_ONLY

    run = checked(db, founder, market(rights=LOCAL_ONLY))
    assert any(not s["rights"]["ai_process"] for s in run["result"]["sources"])
    assert get("backtest.unseen").writes and not get("backtest.robust").writes
    assert runs.read(db, founder, run["id"])["status"] == "done"
    assert START < END
