"""The last answers of a page at once: the right ones, with their age, and renewed when it helps."""

from __future__ import annotations

import ast
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from psycopg.types.json import Jsonb

import finbuzz
from finbuzz.services import run as service_run
from finbuzz.services.registry import all_capabilities, get
from finbuzz.web import answers
from finbuzz.web.fresh import Now, outdated, records_of

from .conftest import HOME
from .data_help import market  # noqa: F401
from .fakes import Fake
from .service_help import go_on
from .test_pages_work import user_of
from .test_workflow_holds import tools  # noqa: F401

FROM = {"Origin": HOME}
MADE = datetime(2026, 12, 24, 15, 0, tzinfo=UTC)
LATER, BEFORE = MADE + timedelta(hours=1), MADE - timedelta(hours=1)
YAHOO = {"provider": "yahoo", "dataset": "prices:NIFTY50"}
MEMBERS = {"provider": "index_history", "dataset": "members:NIFTY50 (with nse_files)"}
YOURS = {"provider": "you", "dataset": "your saved portfolios"}
RULES = {"provider": "rulebook", "dataset": "tax.equity"}


@pytest.fixture
def add(owner, asha, market):  # noqa: F811
    """A finished run of Asha's, as the worker leaves it."""
    user = user_of(owner, "asha@example.com")

    def make(
        ref="market.breadth", given=None, *, ago=timedelta(minutes=30), payload=True,
        status="done", title="Market breadth", who=user, result=None, reason="", steps=(),
    ) -> str:  # fmt: skip
        whole = get(ref).takes.model_validate(given or {}).model_dump(mode="json")
        at = datetime.now(UTC) - ago
        # The newest price of any source here is of today, so no newer day is over.
        held = {
            "status": "ok",
            "as_of": at.isoformat(),
            "sources": [YAHOO],
            "payload": {"headline": "Said then"} if payload else None,
            **(result or {}),
        }
        run = owner.execute(
            "INSERT INTO runs (tenant_id, user_id, kind, ref, title, privacy, status, reason, "
            "input, result, created_at, finished_at) VALUES (%s, %s, 'service', %s, %s, "
            "'personal', %s, %s, %s, %s, %s, %s) RETURNING id",
            (who.tenant_id, who.id, ref, title, status, reason,
             Jsonb({"given": {**whole, **(given or {})}, "explain": False}),
             Jsonb(held) if status == "done" else None, at,
             at if status in ("done", "failed") else None),
        ).fetchone()[0]  # fmt: skip
        for kind in steps:
            owner.execute(
                "INSERT INTO run_steps (tenant_id, run_id, key, kind, name, request, response) "
                "VALUES (%s, %s, 'a', %s, 'x', '{}', '{}')",
                (who.tenant_id, run, kind),
            )
        return str(run)

    return make


def ask(client, *asks: dict) -> list[dict]:
    reply = client.post("/api/answers", headers=FROM, json={"asks": list(asks)})
    assert reply.status_code == 200, reply.text
    return reply.json()["answers"]


BREADTH = {"capability": "market.breadth"}


def test_the_newest_answer_with_the_same_values_comes_at_once(asha, add) -> None:
    add(ago=timedelta(hours=3))
    new = add(ago=timedelta(hours=1))
    add(given={"index": "NIFTY50"}, ago=timedelta(minutes=5))
    add(title="Example: Market breadth", ago=timedelta(minutes=1))
    (one,) = ask(asha, BREADTH)
    assert one["state"] == "there" and one["run"]["id"] == new
    assert one["run"]["result"]["payload"]["headline"] == "Said then" and one["day"]
    assert one["run"]["steps"] == []


def test_each_ask_gets_its_own_place(asha, add) -> None:
    add()
    found = ask(asha, {"capability": "no.such"}, BREADTH, {"capability": "portfolio.save"},
                {"capability": "market.breadth", "given": {"index": 5}},
                {"capability": "market.board"})  # fmt: skip
    assert [f["state"] for f in found] == ["missing", "there", "writes", "wrong", "none"]


def test_an_answer_about_another_day_never_stands_for_today(asha, add) -> None:
    add(given={"on": "2026-01-05"})
    assert ask(asha, BREADTH)[0]["state"] == "none"
    today = datetime.now(fresh_zone()).date().isoformat()
    mine = add(given={"on": today}, ago=timedelta(0))
    assert ask(asha, BREADTH)[0]["run"]["id"] == mine
    old = {"capability": "market.breadth", "given": {"on": "2026-01-05"}}
    assert ask(asha, old)[0]["run"]["input"]["given"]["on"] == "2026-01-05"


def fresh_zone():
    from finbuzz.services.saving import ZONES

    return ZONES["IN"]


def test_a_try_that_failed_is_told_and_the_older_answer_stays(asha, add) -> None:
    old = add(ago=timedelta(hours=2))
    bad = add(ago=timedelta(hours=1), status="failed", reason="the source rests")
    (one,) = ask(asha, BREADTH)
    assert one["run"]["id"] == old
    assert one["last_try"]["run"] == bad and one["last_try"]["why"] == "the source rests"


@pytest.mark.parametrize("why", ["no_portfolio", "empty"])
def test_what_was_taken_away_is_not_shown_from_an_older_answer(asha, add, why) -> None:
    kind = {"ref": "portfolio.list", "title": "Saved portfolios"}
    add(**kind, ago=timedelta(hours=2))
    none = add(**kind, ago=timedelta(hours=1), payload=False, reason="there is no saved portfolio",
               result={"status": "not_evaluable", "reason_code": why})  # fmt: skip
    (one,) = ask(asha, {"capability": "portfolio.list"})
    assert one["state"] == "no_answer" and one["run"]["id"] == none


def test_what_is_being_worked_out_is_named_and_not_started_twice(asha, add, owner) -> None:
    add(ago=timedelta(days=9))
    going = add(status="running", ago=timedelta(0))
    (one,) = ask(asha, {**BREADTH, "renew": True})
    assert one["renewing"] == going and one["outdated"]["code"] == "new_day"
    assert owner.execute("SELECT count(*) FROM runs").fetchone() == (2,)


def test_an_old_answer_renews_itself_once(asha, add, owner) -> None:
    old = add(ago=timedelta(days=9))
    assert ask(asha, BREADTH)[0]["renewing"] is None
    (one,) = ask(asha, {**BREADTH, "renew": True})
    assert one["run"]["id"] == old and one["renewing"]
    assert ask(asha, {**BREADTH, "renew": True})[0]["renewing"] == one["renewing"]
    assert owner.execute("SELECT count(*) FROM runs").fetchone() == (2,)


def test_nothing_of_a_model_starts_by_itself(asha, add, owner) -> None:
    add(ago=timedelta(days=9), steps=("model",))
    (one,) = ask(asha, {**BREADTH, "renew": True})
    assert one["outdated"] and one["renewing"] is None
    assert owner.execute("SELECT count(*) FROM runs").fetchone() == (1,)


def test_a_day_whose_prices_are_late_is_not_asked_for_every_minute(asha, add, owner) -> None:
    long_ago = (datetime.now(UTC) - timedelta(days=9)).isoformat()
    add(ago=timedelta(minutes=20), result={"as_of": long_ago})
    (one,) = ask(asha, {**BREADTH, "renew": True})
    assert one["outdated"]["code"] == "new_day" and one["renewing"] is None


def test_nothing_of_another_person(asha, ravi, add) -> None:
    add()
    assert ask(ravi, BREADTH)[0]["state"] == "none"
    assert ask(ravi, {**BREADTH, "any_values": True, "renew": True})[0]["run"] is None


def test_the_newest_answer_whatever_was_typed(asha, add) -> None:
    """A page may ask for it without knowing one value, also where a service needs some."""
    ref = "research.company"
    add(ref, {"symbol": "INFY"}, ago=timedelta(hours=2))
    mine = add(ref, {"symbol": "TCS"}, ago=timedelta(hours=1))
    held = ask(asha, {"capability": ref, "any_values": True})[0]
    assert held["state"] == "there" and held["run"]["id"] == mine
    assert held["run"]["input"]["given"]["symbol"] == "TCS", "the page can say whose it is"
    assert ask(asha, {"capability": ref})[0]["state"] == "wrong"


def test_a_limit_that_was_changed_makes_the_answers_with_it_old(asha, add, owner) -> None:
    user = user_of(owner, "asha@example.com")
    limits = {"provider": "you", "dataset": "your risk limits"}
    mine = add("portfolio.health", {"portfolio": "Main"}, result={"sources": [YAHOO, limits]})
    sums = add("market.board")
    owner.execute(
        "INSERT INTO risk_limits (tenant_id, key, limits) VALUES (%s, 'k', '{}')", (user.tenant_id,)
    )
    asked = {"capability": "portfolio.health", "given": {"portfolio": "Main"}, "renew": True}
    health, board = ask(asha, asked, {"capability": "market.board"})
    assert health["run"]["id"] == mine and health["outdated"]["code"] == "your_records"
    assert health["renewing"] and board["run"]["id"] == sums and board["outdated"] is None
    assert asha.get(f"/api/runs/{mine}").json()["outdated"]["code"] == "your_records"


# A renewal asks no model


def _by_itself(db, user, name: str, given: dict, **more) -> tuple[dict, Fake]:
    model = Fake("A model wrote this.")
    run = service_run.start(db, user, name, given, by_itself=True)
    return go_on(db, user, run, groq=model, claude=model, **more), model


def test_a_part_that_asks_a_model_is_left_to_the_person(db, founder, tools) -> None:  # noqa: F811
    run, model = _by_itself(db, founder, "t.tell", {"x": 1})
    assert not model.seen and run["status"] == "done"
    assert run["result"]["reason_code"] == "only_you" and "only you start that" in run["reason"]


def test_the_other_view_of_a_plan_is_missing_and_said_to_be(db, founder, monkeypatch) -> None:
    from finbuzz.services import kit
    from finbuzz.services.portfolio import opponent

    def argue(ctx, given) -> kit.Answer:
        _, notes = opponent.argue(ctx, [opponent.Line("Sold 3")])
        return kit.Answer(headline="A plan", notes=notes)

    held = kit.Capability(id="t.plan", service="Data & Rulebook", title="Plan", does="Plan",
                          takes=kit.Given, run=argue)  # fmt: skip
    monkeypatch.setitem(all_capabilities(), held.id, held)
    run, model = _by_itself(db, founder, "t.plan", {})
    assert not model.seen and run["status"] == "done"
    assert "The other view is missing" in str(run["result"]["payload"]["notes"])


def test_what_ended_at_a_model_is_not_tried_again_by_itself(asha, add) -> None:
    ref, given = "research.company", {"symbol": "INFY"}
    first_ = {"capability": ref, "given": given, "renew": True}
    add(ref, given, ago=timedelta(days=3))
    add(ref, given, ago=timedelta(hours=3), payload=False,
        result={"status": "not_evaluable", "reason_code": "only_you"},
        reason="Only you")  # fmt: skip
    held = ask(asha, first_)[0]
    assert held["outdated"]["code"] == "new_day" and held["renewing"] is None
    assert held["last_try"]["why"] == "Only you"


def test_a_page_may_not_ask_for_everything(asha) -> None:
    many = {"asks": [BREADTH] * (answers.MOST + 1)}
    assert asha.post("/api/answers", headers=FROM, json=many).status_code == 422
    assert asha.post("/api/answers", json={"asks": []}).status_code == 403


# When an answer is out of date


def _run(sources, status="ok", as_of="2026-12-24T00:00:00Z", given=None, ref="market.breadth",
         where="IN"):  # fmt: skip
    payload = {} if status in ("ok", "partial") else None
    return {"kind": "service", "status": "done", "ref": ref, "finished_at": MADE,
            "input": {"given": given or {}},
            "result": {"status": status, "as_of": as_of, "sources": sources, "market": where,
                       "payload": payload and {"headline": "x"} if payload else
                       {"headline": "x"} if payload is not None else None}}  # fmt: skip


def _now(**more) -> Now:
    return Now(**{"today": date(2026, 12, 24), "open_day": date(2026, 12, 24), "written": {},
                  "files": None, **more})  # fmt: skip


def first(name: str, at: datetime):
    """Data of this name was there for the first time at that moment."""
    return lambda shares, groups: [at] if name in shares | {f"of {g}" for g in groups} else []


def _code(run, now, **more) -> str:
    return (outdated(run, now, **more) or {}).get("code", "")


NEXT = {"today": date(2026, 12, 28), "open_day": date(2026, 12, 28)}
FIGURES = {"provider": "yahoo", "dataset": "figures:INFY"}
TYPED = {"provider": "you", "dataset": "the goals you entered"}
PRACTICE = {"provider": "you", "dataset": "your practice account"}
NAV = {"provider": "amfi", "dataset": "nav:122639"}


@pytest.mark.parametrize(
    ("sources", "status", "now", "code"),
    [
        ([YAHOO], "ok", {}, ""),
        ([YAHOO], "ok", NEXT, "new_day"),
        ([NAV], "ok", NEXT, "new_day"),
        ([RULES], "ok", NEXT, ""),  # A sum holds.
        ([RULES, TYPED], "ok", NEXT, ""),
        ([PRACTICE], "ok", NEXT, "new_day"),  # What it is worth is of its day.
        ([YAHOO, YOURS], "ok", {"written": {"portfolio": LATER}}, "your_records"),
        ([YAHOO, YOURS], "ok", {"written": {"portfolio": BEFORE}}, ""),
        ([YAHOO, YOURS], "ok", {"written": {"practice": LATER}}, ""),  # Another record.
        ([PRACTICE], "ok", {"written": {"practice": LATER}}, "your_records"),
        ([TYPED], "ok", {"written": {"portfolio": LATER, "limits": LATER}}, ""),
        ([YAHOO], "ok", {"written": {"portfolio": LATER}}, ""),
        ([YAHOO], "ok", {"files": LATER}, ""),  # Nothing was missing.
        ([YAHOO], "partial", {"files": LATER}, "more_data"),
        ([YAHOO], "partial", {"files": BEFORE}, ""),
        ([], "missing", {"files": LATER}, "more_data"),
        ([YAHOO], "partial", {"came": first("NIFTYIT", LATER)}, "more_data"),
        ([YAHOO], "partial", {"came": first("NIFTYIT", BEFORE)}, ""),
        # Somebody looked at one share. That is no reason to count a market again.
        ([YAHOO], "partial", {"came": first("ZOMATO", LATER)}, ""),
        ([MEMBERS], "partial", {"came": first("of NIFTY50", LATER)}, "more_data"),
    ],
)  # fmt: skip
def test_why_an_answer_is_out_of_date(sources, status, now, code) -> None:
    assert _code(_run(sources, status), _now(**now)) == code


def test_an_answer_about_a_time_long_over_does_not_grow_old_each_day() -> None:
    """A back-test until 2022, and a check of the yearly figures of March."""
    test = _run([{"provider": "nse_files", "dataset": "prices, splits and dividends of 50 shares"}],
                as_of="2022-10-18T00:00:00Z", ref="backtest.run")  # fmt: skip
    yearly = _run([FIGURES], as_of="2026-03-31T00:00:00Z", ref="research.forensic")
    assert _code(test, _now(**NEXT)) == _code(yearly, _now(**NEXT)) == ""
    later = _now(today=date(2027, 2, 1), open_day=date(2027, 2, 1))
    assert _code(yearly, later) == "new_day" and _code(test, later) == ""
    old = _run([YAHOO], "stale", as_of="2026-12-01T00:00:00Z")
    assert _code(old, _now()) == "new_day", "old prices are no answer about the past"


def test_an_answer_about_an_option_day_that_has_passed_is_out_of_date() -> None:
    """Nothing can happen any more on a last day that is over."""
    ahead = _run([TYPED], given={"expiry": "2026-12-29"}, ref="options.expiry")
    assert _code(ahead, _now()) == ""
    assert _code(ahead, _now(**NEXT)) == ""  # 28 December: it is still to come.
    later = _now(today=date(2026, 12, 30), open_day=date(2026, 12, 29))
    assert _code(ahead, later) == "new_day"


def test_an_answer_from_before_the_service_said_more_is_out_of_date() -> None:
    """A sum of typed values never grows old by itself, but the page needs what is in it now."""
    held = get("goals.plan")
    now = _now()
    before = _run([TYPED], ref="goals.plan") | {"finished_at": held.remade - timedelta(minutes=1)}
    assert _code(before, now) == "new_way"
    assert _code(before | {"finished_at": held.remade}, now) == ""


def test_the_prices_in_an_answer_about_yearly_figures_grow_old() -> None:
    """Its day is the end of the year, because that is its oldest part."""
    share = _run([FIGURES, YAHOO], as_of="2026-03-31T00:00:00Z", ref="research.company")
    assert _code(share, _now()) == ""
    assert "worked out on Thu 24 Dec 2026" in outdated(share, _now(**NEXT))["why"]


def test_that_nothing_was_found_holds_for_one_day() -> None:
    none = {"provider": "you", "dataset": "the values you entered; nothing was found elsewhere"}
    run = _run([none], as_of=MADE.isoformat(), ref="news.calendar")
    assert _code(run, _now()) == "" and _code(run, _now(**NEXT)) == "new_day"


def test_an_answer_of_today_is_over_when_the_day_is() -> None:
    run = _run([PRACTICE], as_of=MADE.isoformat(), ref="practice.account")
    assert _code(run, _now()) == ""
    assert "of Thu 24 Dec 2026, and that day is over" in outdated(
        run, _now(today=date(2026, 12, 25)))["why"]  # fmt: skip


def test_an_american_answer_is_compared_with_the_american_day() -> None:
    run = _run([YAHOO], as_of="2026-12-23T00:00:00Z", where="US")
    assert _code(run, _now(us_day=date(2026, 12, 23))) == ""
    assert _code(run, _now(us_day=date(2026, 12, 24))) == "new_day"


def test_the_day_that_a_schedule_wrote_is_no_day_of_the_past() -> None:
    """It ran on the 24th for the 24th. On the 28th its answer is old, unless you asked for that
    day."""
    run = _run([YAHOO], given={"on": "2026-12-24"})
    assert _code(run, _now(**NEXT)) == "new_day"
    assert _code(run, _now(**NEXT), day_typed=True) == ""


def test_every_record_of_yours_has_a_name_that_is_known() -> None:
    """A service that names a new record of yours has to be added in fresh.py."""
    typed = {"your broker's trade file", "your choice", "your goal", "your idea", "your judgement",
             "your list of shares", "your own word", "your own words", "your plan", "your question",
             "your questions and answers", "your request", "your runs in Finbuzz", "your tasks",
             "your text", "your trades", "your words"}  # fmt: skip
    names = set()
    for file in Path(finbuzz.__file__).parent.rglob("*.py"):
        for node in ast.walk(ast.parse(file.read_text())):
            called = getattr(node, "func", None)
            name = getattr(called, "attr", getattr(called, "id", ""))
            if isinstance(node, ast.Call) and name in ("own", "keep_private") and node.args:
                last = node.args[-1]
                if isinstance(last, ast.Constant) and str(last.value).startswith("your "):
                    names.add(last.value)
    assert len(names) > 20
    unknown = {n for n in names if not records_of([{"provider": "you", "dataset": n}])}
    assert unknown == typed


def test_only_the_share_that_was_asked_about_counts() -> None:
    run = _run([], "missing", given={"symbol": "INFY"}, ref="research.company")
    assert _code(run, _now(came=first("INFY", LATER))) == "more_data"
    assert _code(run, _now(came=first("TCS", LATER))) == ""


def test_what_you_saved_for_the_share_renews_its_answer(asha, add) -> None:
    """You typed who owns the company on another page. This one must not go on saying No answer."""
    ref, asked = (
        "sectors.ownership",
        {"capability": "sectors.ownership", "given": {"symbol": "ABC"}},
    )
    quarter = {"period_end": "2026-09-30", "published": "2026-10-15", "promoter": 50.0}
    nothing = {"status": "missing", "reason_code": "no_shareholding", "sources": []}
    add(ref, {"symbol": "ABC"}, ago=timedelta(hours=1), payload=False, result=nothing)
    assert ask(asha, asked)[0]["outdated"] is None
    add(ref, {"symbol": "XYZ", "quarters": [quarter]})
    add(ref, {"symbol": "ABC", "quarters": [quarter]}, title="Example: Who owns it")
    assert ask(asha, asked)[0]["outdated"] is None, "another share, and made-up figures"
    add(ref, {"symbol": "ABC", "quarters": [quarter]})
    held = ask(asha, asked)[0]
    assert held["state"] == "no_answer" and held["outdated"]["code"] == "your_records"


def test_an_answer_about_a_past_day_stays() -> None:
    run = _run([YAHOO], given={"on": "2026-01-05"}, as_of="2026-01-05T00:00:00Z")
    assert _code(run, _now(open_day=date(2026, 12, 28))) == ""


def test_data_that_came_later_is_found_in_the_database(asha, add, owner) -> None:
    mine = add(result={"status": "partial", "reason_code": "part_missing"})
    assert ask(asha, BREADTH)[0]["outdated"] is None
    owner.execute(
        "INSERT INTO market.coverage (source, dataset, market, key, first_day, up_to, begun_at) "
        "VALUES ('yahoo', 'prices', 'IN', 'NIFTYIT', '2020-01-01', '2026-12-24', now())"
    )
    (one,) = ask(asha, {**BREADTH, "renew": True})
    assert one["run"]["id"] == mine and one["outdated"]["code"] == "more_data"
    assert one["renewing"]
