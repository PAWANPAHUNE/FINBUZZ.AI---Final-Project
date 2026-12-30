"""The service "Backtest a strategy", from the form to the saved try, on made-up prices."""

from __future__ import annotations

import csv
import io
from datetime import date
from decimal import Decimal as D

import pytest
from pydantic import ValidationError

from finbuzz.core.contracts import Rights
from finbuzz.files import store as files
from finbuzz.harness import runs
from finbuzz.harness.engine import advance
from finbuzz.models.contracts import Paused
from finbuzz.quant import spec, store
from finbuzz.services import run as service_run
from finbuzz.services.backtest.run import EXAMPLE
from finbuzz.services.kit import CannotDo
from finbuzz.services.registry import get
from finbuzz.web.problems import problems
from finbuzz.workflows import engine as flow
from finbuzz.workflows.library import ready

from .conftest import HOME, member
from .fake_data import ALL_RIGHTS, LOCAL_ONLY, FakeData, weekdays
from .fakes import Fake
from .quant_help import rules_of, set_rates
from .service_help import go_on, run_capability

DAYS = weekdays(date(2023, 1, 2), 700)
START, END = DAYS[250], DAYS[650]
NAMES = ["ANT", "BEE", "CAT", "DOG", "EEL"]
RULES = rules_of(
    id="above-average", title="Above the average", universe={"index": "NIFTY50"},
    enter="close > sma(close, 50)", rank_by="change(close, 20)",
    exit={"when": "close < sma(close, 50)"}, size={"weight_percent": 40},
    limits={"positions": 2, "most_in_one_percent": 40},
)  # fmt: skip
LISTED = spec.build(spec.plain(RULES) | {"universe": {"symbols": NAMES}})


def market(kind: type[FakeData] = FakeData, rights: Rights = ALL_RIGHTS) -> FakeData:
    """Five shares and their index. EEL leaves the index in the middle, and CAT comes for it."""
    fake = kind(today=date(2026, 6, 30), rights=rights)
    for n, name in enumerate(NAMES):
        fake.share(name, start=DAYS[0], days=700, price=100 + 50 * n, trend=0.03, wiggle=1.5,
                   seed=n + 1)  # fmt: skip
    fake.share("NIFTY50", start=DAYS[0], days=700, price=20_000, trend=0.04, wiggle=0.8, volume=0,
               kind="index")  # fmt: skip
    fake.split("BEE", DAYS[400], 2)
    fake.dividend("ANT", DAYS[430], 3)
    fake.index("NIFTY50", ["ANT", "BEE", "DOG"], since=DAYS[0])
    fake.index("NIFTY50", ["EEL"], since=DAYS[0], until=DAYS[449])
    fake.index("NIFTY50", ["CAT"], since=DAYS[450])
    set_rates(fake)
    return fake


def asked(rules: spec.Strategy | str = RULES, start: date = START, end: date = END, **more) -> dict:
    text = rules if isinstance(rules, str) else spec.write(rules)
    return {"strategy": text, "start": start, "end": end, "cash": 1_000_000, **more}


def backtested(db, user, given: dict | None = None, data: FakeData | None = None) -> dict:
    return run_capability(db, user, "backtest.run", given or asked(), data=data or market())


def fact(run: dict, label: str):
    return next(f["value"] for f in run["result"]["payload"]["facts"] if f["label"] == label)


def table(run: dict, title: str) -> list[list]:
    found = [t for t in run["result"]["payload"]["tables"] if t["title"].startswith(title)]
    return found[0]["rows"] if found else []


def rows_in(db, user, name: str) -> int:
    with db.space(user.tenant_id) as conn:
        return conn.execute(f"SELECT count(*) AS n FROM {name}").fetchone()["n"]


@pytest.fixture
def done(db, founder) -> dict:
    return backtested(db, founder)


# What a person sees


def test_a_test_gives_money_trades_and_what_was_refused(db, founder, done) -> None:
    result = done["result"]
    assert result["status"] == "ok" and result["output_class"] == "calculation", done["reason"]
    told = result["payload"]
    assert "not a forecast" in told["headline"] and "₹10,00,000 became ₹" in told["headline"]
    bought = {(share, day) for share, day, *_ in table(done, "Trades")}
    still = {(share, day) for share, day, *_ in table(done, "Still held")}
    assert fact(done, "Charges paid") > 0 and fact(done, "Finished trades") == len(bought - still)
    assert "stop" not in str(table(done, "Trades")) and table(done, "What was not filled")
    assert table(done, "The rules that were tested")[0][0].startswith("Looks at the members of")
    [chart] = told["charts"]
    assert set(chart["series"]) == {"This strategy", "The same money in the NIFTY50"}
    assert chart["series"]["This strategy"][-1] == fact(done, "Account at the end")
    assert told["data"]["summary"]["days"] == len(chart["x"])
    # Hundreds of answers of one source are one source each.
    assert len(result["sources"]) < 20


def test_the_last_fifth_is_held_back_and_never_read(db, founder) -> None:
    fake = market()
    seen = set()
    real = fake.many_bars
    fake.many_bars = lambda *a, **m: seen.add((a[2], m["known_on"])) or real(*a, **m)
    run = backtested(db, founder, data=fake)
    held = [d for d in DAYS if START <= d <= END]
    first = held[-81]  # 401 days: a fifth of them, rounded up.
    data = run["result"]["payload"]["data"]
    assert data["held_back"] == [f"{first}", f"{END}"]
    assert data["summary"]["end"] == f"{held[-82]}" and fact(run, "Held back from") == f"{first}"
    assert seen == {(held[-82], held[-82])}


def test_the_same_test_later_gives_the_same_figures(db, founder, done) -> None:
    again = backtested(db, founder)
    a, b = (r["result"]["payload"] for r in (done, again))
    assert a["data"]["summary"] == b["data"]["summary"] and a["charts"] == b["charts"]
    one, two = ([t for t in p["tables"] if t["title"] != "Files"] for p in (a, b))
    assert one == two and a["data"]["version_id"] == b["data"]["version_id"]
    assert [fact(r, "Tests of this strategy so far") for r in (done, again)] == [1, 2]


def test_the_files_hold_every_day_and_every_trade(db, founder, done) -> None:
    data = done["result"]["payload"]["data"]
    linked = [address for _, address in table(done, "Files")]
    assert sorted(linked) == sorted(f"/files/{id_}" for id_ in data["files"].values())
    assert sorted(data["files"].values()) == sorted(done["result"]["payload"]["files"])
    held = {
        name: list(
            csv.DictReader(io.StringIO(files.read(db, founder.tenant_id, id_).content.decode()))
        )
        for name, id_ in data["files"].items()
    }
    assert len(held["returns"]) == data["summary"]["days"]
    assert float(held["returns"][-1]["account"]) == data["summary"]["final"]
    assert len(held["trades"]) == len(table(done, "Trades"))
    charges = sum(D(r["charges"]) for r in held["orders"])
    assert float(charges) == data["summary"]["costs"]
    grown = D(1_000_000)
    for row in held["returns"][1:]:
        grown *= 1 + D(row["change"])
    assert float(grown) == pytest.approx(data["summary"]["final"], rel=1e-6)


# What is saved


def test_one_test_is_one_version_and_one_try(db, founder, done) -> None:
    data = done["result"]["payload"]["data"]
    with db.space(founder.tenant_id) as conn:
        row, back = store.read_version(conn, data["version_id"])
        [tried] = conn.execute("SELECT * FROM quant_tries").fetchall()
    assert back == RULES and (row["name"], row["made_by"]) == ("Above the average", "you")
    assert (tried["id"], tried["kind"], tried["family"]) == (data["try_id"], "test", RULES.id)
    assert (tried["start_day"], tried["end_day"]) == (START, date.fromisoformat(
        data["summary"]["end"]))  # fmt: skip
    assert tried["summary"] == data["summary"] and tried["returns_file"] == data["files"]["returns"]
    assert tried["run_id"] == done["id"]


def test_a_saved_strategy_is_tested_by_its_name(db, founder, done) -> None:
    by_name = backtested(db, founder, asked("above THE average"))
    ids = [r["result"]["payload"]["data"]["version_id"] for r in (done, by_name)]
    assert ids[0] == ids[1] and fact(by_name, "Saved as") == "Above the average, version 1"
    assert not any("saved as a version" in n for n in by_name["result"]["payload"]["notes"])
    lost = backtested(db, founder, asked("Nothing of mine"))
    assert lost["result"]["status"] == "missing" and "no strategy called" in lost["reason"]


def test_nobody_else_sees_or_uses_it(db, settings, owner, founder, done) -> None:
    ravi = member(settings, owner, "ravi@example.com")
    run = backtested(db, ravi, asked("Above the average"))
    assert run["result"]["status"] == "missing" and rows_in(db, ravi, "quant_tries") == 0
    with pytest.raises(files.NoFile):
        files.read(db, ravi.tenant_id, done["result"]["payload"]["files"][0])


def test_a_later_test_keeps_away_from_the_days_that_are_held_back(db, founder, done) -> None:
    first, last = done["result"]["payload"]["data"]["held_back"]
    longer = backtested(db, founder, asked(start=DAYS[200], end=DAYS[690]))
    data = longer["result"]["payload"]["data"]
    assert data["held_back"] == [first, last] and data["summary"]["end"] < first
    inside = backtested(db, founder, asked(start=date.fromisoformat(first), end=DAYS[690]))
    assert inside["result"]["reason_code"] == "held_back" and "only 40 other" in inside["reason"]
    assert "are held back for this strategy" in inside["reason"]


def test_a_new_title_or_id_does_not_free_the_days_that_are_held_back(db, founder, done) -> None:
    old = done["result"]["payload"]["data"]
    plain, longer = spec.plain(RULES), {"start": DAYS[200], "end": DAYS[690]}
    other = {"enter": "close > sma(close, 40)", "title": "New"}  # New rules, the same `id`.
    for changed in ({"title": "New"}, {"title": "New", "id": "new"}, other):
        run = backtested(db, founder, asked(spec.build(plain | changed), **longer))
        data = run["result"]["payload"]["data"]
        assert (data["name"], data["held_back"]) == ("Above the average", old["held_back"])
        assert any("saved as a version of Above the average" in n
                   for n in run["result"]["payload"]["notes"])  # fmt: skip
    assert fact(run, "Saved as") == "Above the average, version 4"
    with db.space(founder.tenant_id) as conn:
        store.save_version(conn, "A copy", RULES, "you")
    copy = backtested(db, founder, asked("A copy", **longer))["result"]["payload"]["data"]
    assert (copy["name"], copy["held_back"]) == ("Above the average", old["held_back"])
    [note] = [n for n in run["result"]["payload"]["notes"] if "Not tested either" in n]
    assert f"40 trading days from {DAYS[651]:%d %b %Y} to {DAYS[690]:%d %b %Y}" in note
    assert rows_in(db, founder, "quant_holdouts") == 1


def test_a_test_after_the_days_that_are_held_back_says_that_it_looks_back(db, founder) -> None:
    first = backtested(db, founder, asked(end=DAYS[520]))
    later = backtested(db, founder, asked(start=DAYS[480], end=DAYS[690]))
    assert first["result"]["payload"]["data"]["held_back"][1] == f"{DAYS[520]}"
    assert later["result"]["payload"]["data"]["summary"]["start"] == f"{DAYS[521]}"
    said = [any("may look back on them" in n for n in r["result"]["payload"]["notes"])
            for r in (first, later)]  # fmt: skip
    assert said == [False, True]


def test_a_file_whose_try_could_not_be_counted_is_named(db, founder, monkeypatch) -> None:
    def full(*_, **__):
        raise CannotDo("no place", "full")

    monkeypatch.setattr(store, "count_try", full)
    run = backtested(db, founder)
    assert run["result"]["payload"] is None and "no place" in run["reason"]
    assert "stays under Files" in run["reason"] and "not counted" in run["reason"]
    names = ("files", "strategies", "quant_holdouts", "quant_tries")
    assert [rows_in(db, founder, name) for name in names] == [1, 0, 0, 0]


def test_an_account_that_never_fell_has_no_worst_fall_to_date(db, founder) -> None:
    never = spec.build(spec.plain(RULES) | {"enter": "price < 0"})
    run = backtested(db, founder, asked(never))
    assert fact(run, "Worst fall") == 0 == fact(run, "Length of the worst fall")
    assert fact(run, "Worst fall began on") == "no fall" == fact(run, "Worst fall was over on")


@pytest.mark.parametrize("end, days", [(DAYS[290], 41), (DAYS[498], 249)])
def test_a_first_test_that_is_too_short_fixes_nothing(db, founder, end, days) -> None:
    run = backtested(db, founder, asked(end=end))
    assert run["result"]["reason_code"] == "too_short" and f"These are {days}" in run["reason"]
    names = ("strategies", "strategy_versions", "quant_holdouts", "quant_tries", "files")
    assert [rows_in(db, founder, name) for name in names] == [0] * 5
    assert backtested(db, founder)["result"]["status"] == "ok"


# What is refused or not complete


def test_a_rule_that_looks_ahead_is_refused_before_anything_runs(db, founder) -> None:
    text = EXAMPLE.replace("close > sma(close, slow)", "close > lag(close, -1)", 1)
    with pytest.raises(ValidationError) as caught:
        service_run.start(db, founder, "backtest.run", asked(text))
    [said] = problems(caught.value, get("backtest.run"))
    assert said["field"] == "strategy"
    assert "enter:" in said["problem"] and "a rule never looks ahead" in said["problem"]
    assert rows_in(db, founder, "runs") == 0


def test_the_form_shows_the_example_and_names_the_fault(asha) -> None:
    page = asha.get("/capabilities/backtest.run?example=1").text
    assert "Above the 200-day average" in page and "<textarea" in page
    sent = {"strategy": EXAMPLE.replace("sma(close, slow)", "sma(open)"), "start": "2018-01-01",
            "end": "2023-12-29", "cash": "1000000"}  # fmt: skip
    answer = asha.post("/capabilities/backtest.run", data=sent, headers={"Origin": HOME})
    assert "write it as sma(close, 20)" in answer.text


class Unsplit(FakeData):
    """Nobody can say whether CAT was split."""

    def bars(self, symbol, start, end=None, **more):
        found = super().bars(symbol, start, end, **more)
        if symbol != "CAT":
            return found
        note = "No source could say whether CAT had a split or bonus in that time."
        return found.model_copy(update={"adjusted": False, "notes": (note,)})


def test_a_share_without_split_data_is_left_out_by_name(db, founder) -> None:
    run = backtested(db, founder, asked(LISTED), market(Unsplit))
    result = run["result"]
    assert (result["status"], result["reason_code"]) == ("partial", "data_gaps")
    assert [r[0] for r in table(run, "Shares that are not in this test")] == ["CAT"]
    assert "No source could say" in table(run, "Shares that are not in this test")[0][1]
    assert any("1 share could not be tested: CAT" in n for n in result["payload"]["notes"])
    assert "CAT" not in {r[0] for r in table(run, "Trades")}
    assert any("You chose these shares today" in n for n in result["payload"]["notes"])


def test_an_index_with_a_missing_member_is_not_trusted(db, founder) -> None:
    run = backtested(db, founder, data=market(Unsplit))
    result = run["result"]
    assert (result["status"], result["reason_code"]) == ("partial", "survivorship")
    assert any("Do not rely on this result" in n and "CAT" in n for n in result["payload"]["notes"])
    assert "Some shares are missing" in result["payload"]["headline"]


def test_an_index_cannot_be_bought_but_a_fund_can(db, founder) -> None:
    with pytest.raises(spec.BadStrategy, match="NIFTYBEES"):
        rules_of(universe={"symbols": ["NIFTY50"]})
    fake = market()
    fake.share("VALUEONLY", start=DAYS[0], days=700, volume=0, wiggle=1)
    only = spec.build(spec.plain(LISTED) | {"universe": {"symbols": ["VALUEONLY"]}})
    run = backtested(db, founder, asked(only), fake)
    assert run["result"]["payload"] is None and "NIFTYBEES" in run["reason"]


def test_a_source_that_does_not_allow_it_is_named(db, founder) -> None:
    closed = Rights(store=True, display_owner=True, ai_process=True)
    run = backtested(db, founder, data=market(rights=closed))
    assert run["result"]["reason_code"] == "right_missing:derive"
    assert "synthetic" in run["reason"] and "to test rules with it" in run["reason"]
    assert rows_in(db, founder, "quant_tries") == 0 == rows_in(db, founder, "strategies")


def test_what_may_not_be_kept_leaves_no_file_and_still_counts(db, founder) -> None:
    run = backtested(db, founder, data=market(rights=Rights(display_owner=True, derive=True)))
    payload = run["result"]["payload"]
    assert payload["files"] == [] and payload["data"]["summary"]["trades"] > 0
    with db.space(founder.tenant_id) as conn:
        [tried] = conn.execute("SELECT summary, returns_file FROM quant_tries").fetchall()
    assert tried == {"summary": {"sharpe_day": None}, "returns_file": None}


def test_the_answer_is_whole_when_no_model_may_see_it(db, founder) -> None:
    run = run_capability(db, founder, "backtest.run", asked(), data=market(rights=LOCAL_ONLY))
    assert run["result"]["status"] == "ok" and fact(run, "Worst fall") < 0
    # A label and a `how` may go out all the same, so they say nothing about these prices.
    other = backtested(db, founder, asked(start=DAYS[350]), market(rights=LOCAL_ONLY))
    said = [[(f["label"], f["how"]) for f in r["result"]["payload"]["facts"]] for r in (run, other)]
    assert said[0] == said[1]
    assert fact(run, "Account at the end") != fact(other, "Account at the end")


def test_futures_and_us_indices_are_refused_in_plain_words(db, founder) -> None:
    future = spec.build(spec.plain(RULES) | {"segment": "future"})
    assert "segment: delivery" in backtested(db, founder, asked(future))["reason"]
    us = spec.build({**spec.plain(RULES), "market": "US", "universe": {"index": "SP500"},
                     "costs": {"slippage_bps": 5}})  # fmt: skip
    assert "Name the shares under symbols" in backtested(db, founder, asked(us))["reason"]
    assert rows_in(db, founder, "strategies") == 0


def test_us_shares_are_tested_in_dollars_with_their_own_fees(db, founder) -> None:
    fake = FakeData(today=date(2026, 6, 30))
    for n, name in enumerate(("AAPL", "MSFT")):
        fake.share(name, start=DAYS[0], days=700, price=150 + 150 * n, trend=0.03, wiggle=1.8,
                   seed=n + 3, market="US")  # fmt: skip
    fake.share("SP500", start=DAYS[0], days=700, price=4500, wiggle=0.8, volume=0, market="US",
               kind="index")  # fmt: skip
    fake.split("AAPL", DAYS[400], 4, "US")
    rules = spec.build({
        **spec.plain(RULES), "id": "us", "market": "US",
        "universe": {"symbols": ["AAPL", "MSFT"]}, "costs": {"broker": {"flat": 1}},
    })  # fmt: skip
    run = backtested(db, founder, asked(rules, cash=100_000), fake)
    payload = run["result"]["payload"]
    assert run["result"]["status"] == "ok", run["reason"]
    assert "$100,000.00 became $" in payload["headline"]
    assert "The SP500 changed by" in payload["headline"] and fact(run, "Finished trades") > 0
    assert {f["unit"] for f in payload["facts"] if f["label"].startswith("Charges")} == {"USD"}
    assert any("28 May 2024" in n for n in payload["notes"])
    assert not any("price limit" in n for n in payload["notes"])  # There is none there.


def test_older_charges_are_told_in_money(db, founder) -> None:
    fake = market()
    fake._rules["stt.delivery.buy"].clear()
    fake.set_rule("stt.delivery.buy", 0.1, start=DAYS[400])
    run = backtested(db, founder, data=fake)
    assert fact(run, "Oldest rates in the rule book") == f"{DAYS[400]}"
    assert 0 < fact(run, "Charges counted at these later rates") < fact(run, "Charges paid")


# A run that is stopped


@pytest.mark.parametrize("at", ["many_bars", "actions", "rule"])
def test_a_run_that_was_stopped_goes_on_to_the_same_result(db, founder, done, at: str) -> None:
    fake, calls = market(), []
    real = getattr(fake, at)

    def ask(*given, **more):
        calls.append(1)
        if len(calls) == 3:
            raise Paused("test", "stopped", None)
        return real(*given, **more)

    setattr(fake, at, ask)
    run_id = service_run.start(db, founder, "backtest.run", asked())
    assert go_on(db, founder, run_id, data=fake)["status"] == "paused"
    run = go_on(db, founder, run_id, data=fake)
    data, before = (r["result"]["payload"]["data"] for r in (run, done))
    assert data["summary"] == before["summary"] and rows_in(db, founder, "quant_tries") == 2
    assert rows_in(db, founder, "files") == 6


def test_prices_that_changed_while_it_was_stopped_are_not_mixed(db, founder, monkeypatch) -> None:
    def stop(*_: object, **__: object):
        raise Paused("test", "stopped", None)

    run_id = service_run.start(db, founder, "backtest.run", asked())
    with monkeypatch.context() as patch:
        patch.setattr("finbuzz.services.backtest.run.engine.run", stop)
        assert go_on(db, founder, run_id, data=market())["status"] == "paused"
    other = market()
    other.split("DOG", DAYS[300], 3)
    run = go_on(db, founder, run_id, data=other)
    assert run["result"]["reason_code"] == "data_changed" and "Start it again" in run["reason"]
    assert rows_in(db, founder, "quant_tries") == 0


def test_the_future_in_the_prices_stops_the_test(db, founder, monkeypatch) -> None:
    monkeypatch.setattr("finbuzz.quant.cheats.same_when_cut", lambda *_: ["BEE saw tomorrow"])
    run = backtested(db, founder)
    assert run["result"]["reason_code"] == "future_data" and "BEE saw tomorrow" in run["reason"]
    assert rows_in(db, founder, "quant_tries") == 0


# Checks of the brief


def test_buy_and_hold_of_a_fund_is_the_change_of_the_fund_minus_costs(db, founder) -> None:
    fake = FakeData(today=date(2026, 6, 30))
    set_rates(fake)
    fake.share("NIFTYBEES", start=DAYS[0], days=700, price=200, trend=0.05, wiggle=0.8, kind="etf")
    fake.share("NIFTY50", start=DAYS[0], days=700, price=20_000, trend=0.05, wiggle=0.8, volume=0,
               kind="index")  # fmt: skip
    hold = rules_of(
        id="hold", title="Hold the fund", universe={"symbols": ["NIFTYBEES"]}, enter="price > 0",
        exit={"when": "price < 0"}, size={"weight_percent": 99}, costs={"slippage_bps": 5},
        limits={"positions": 1, "most_in_one_percent": 99},
    )  # fmt: skip
    run = backtested(db, founder, asked(hold), fake)
    s, [held] = run["result"]["payload"]["data"]["summary"], table(run, "Still held")
    _, bought, price, shares, last, *_ = held
    assert bought == f"{DAYS[251]}" and s["trades"] == 0
    change = s["final"] - 1_000_000
    assert change == pytest.approx(shares * (last - price) - s["costs"], abs=0.01)
    # The fund itself: from its opening on that day to its close on the last, for 99% of the money.
    rows = fake.bars("NIFTYBEES", DAYS[251], date.fromisoformat(s["end"])).rows
    fund = rows[-1].close / rows[0].open - 1
    assert s["change"] == pytest.approx(0.99 * fund, abs=0.002) and s["change"] < 0.99 * fund


def test_the_ready_workflow_tests_shares_gold_or_cash_and_makes_a_report(db, founder) -> None:
    held, first = ready()["backtest-one"], date(2018, 1, 1)
    fake = FakeData(today=date(2026, 6, 30))
    set_rates(fake)
    for name, trend, wiggle in (("NIFTYBEES", 0.03, 1.2), ("GOLDBEES", 0.03, 0.9),
                                ("LIQUIDBEES", 0.0, 0.01), ("NIFTY50", 0.03, 1.0)):  # fmt: skip
        fake.share(name, start=first, days=1900, price=100, trend=trend, wiggle=wiggle,
                   seed=len(name), kind="etf")  # fmt: skip
    run_id = flow.start(db, founder, held, held.example)
    models = {"groq": Fake("no"), "claude": Fake("no")}
    advance(db, founder.tenant_id, run_id, models, lambda run: flow.carry(run, fake))
    run = runs.read(db, founder, run_id)
    test, report = run["result"]["payload"]["parts"]
    assert run["result"]["status"] == "ok" and "The report is ready" in report["headline"]
    assert test["data"]["summary"]["trades"] > 5
    assert {r[0] for r in test["tables"][1]["rows"]} <= {"NIFTYBEES", "GOLDBEES", "LIQUIDBEES"}
