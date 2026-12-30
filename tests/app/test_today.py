"""`GET /api/today`: from what is saved, with its day, never a word of advice, nobody else's."""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta

import pytest
from psycopg.types.json import Jsonb

from finbuzz.core.db import Database
from finbuzz.core.identity import User
from finbuzz.harness import approvals
from finbuzz.services.saving import ZONES
from finbuzz.web.today import page, rules, saved
from finbuzz.web.today.rules import ORDER, RULES

from .data_help import market  # noqa: F401
from .portfolio_help import saved as save
from .test_pages_work import user_of

LAST, BEFORE = date(2026, 12, 24), date(2026, 12, 23)
NOW = datetime(2026, 12, 24, 20, 0, tzinfo=ZONES["IN"])
HOLDINGS = [
    {"symbol": "INFY", "quantity": "10", "average_cost": "1400"},
    {"symbol": "HDFCBANK", "quantity": "20", "average_cost": "1500"},
]


@pytest.fixture
def web(settings):
    made = Database(settings.app_url)
    made.open()
    yield made
    made.close()


@pytest.fixture
def me(founder) -> User:
    assert founder.user_class == "founder"
    return founder


def price(owner, symbol: str, *closes: float, source: str = "yahoo", days=(BEFORE, LAST)) -> None:
    for day, close in zip(days, closes, strict=True):
        owner.execute(
            "INSERT INTO market.prices (source, market, symbol, day, open, high, low, close, "
            "volume) VALUES (%s, 'IN', %s, %s, %s, %s, %s, %s, 5)",
            (source, symbol, day, close, close, close, close),
        )


def split(owner, symbol: str, day: date, value: float = 2, kind="split", source="nse_files"):
    owner.execute(
        "INSERT INTO market.actions (source, market, symbol, kind, ex_day, value) "
        "VALUES (%s, 'IN', %s, %s, %s, %s)", (source, symbol, kind, day, value),
    )  # fmt: skip


def told(owner, symbol: str, day: date, kind: str = "results") -> None:
    owner.execute(
        "INSERT INTO market.events (source, market, kind, day, symbol, title) "
        "VALUES ('nse_files', 'IN', %s, %s, %s, 'Told by the company')", (kind, day, symbol),
    )  # fmt: skip


def dates_listed(owner, until: date = date(2027, 2, 1)) -> None:
    owner.execute(
        "INSERT INTO market.files (hash, name, kind, status, first_day, last_day) "
        "VALUES ('x', 'x.csv', 'company events', 'read', %s, %s)", (LAST, until),
    )  # fmt: skip


def position(owner, user: User, symbol: str, **more) -> None:
    row = {
        "tenant_id": user.tenant_id, "symbol": symbol, "market": "IN", "kind": "swing",
        "statement": "A test", "status": "active", "quantity": 10, "average_entry": 100,
        "opened_on": date(2026, 6, 1), "stop": 90, "made_on": date(2026, 6, 1),
        "fingerprint": symbol, **more,
    }  # fmt: skip
    names = ", ".join(row)
    owner.execute(
        f"INSERT INTO theses ({names}) VALUES ({', '.join(['%s'] * len(row))})", list(row.values())
    )


def set_limits(owner, user: User, **more) -> None:
    held = {"market": "IN", "account": "100000", **more}
    owner.execute(
        "INSERT INTO risk_limits (tenant_id, key, limits) VALUES (%s, 'k', %s)",
        (user.tenant_id, Jsonb(held)),
    )


@pytest.fixture
def own(owner, market, db, web, me):  # noqa: F811
    """Ten INFY and twenty HDFCBANK, counted on a day before the two with prices."""

    def make(**given) -> User:
        save(db, web, me, **{"holdings": HOLDINGS, "counted_on": "2026-12-01", **given})
        return me

    return make


@pytest.fixture
def ask(owner, market, web):  # noqa: F811
    def day(user: User, now: datetime = NOW) -> dict:
        return page.today(web, user, now)

    return day


def _why(made: dict, rule: str) -> str:
    return " ".join(x["why"] for x in made["not_looked_at"] if x["rule"] == rule)


def _looks(made: dict, rule: str) -> list[dict]:
    return [x for x in made["look_at"] if x["rule"] == rule]


# The market and your money


def test_with_nothing_saved_it_says_what_is_missing_and_never_that_all_is_well(ask, me) -> None:
    made = ask(me)
    assert made["market"]["status"] == "none"
    assert "No closing price" in made["market"]["says"]
    assert made["money"] is None and made["look_at"] == []
    assert _why(made, "over_limit") and _why(made, "old_data")


def test_the_market_and_your_money_come_from_the_same_two_days(owner, own, ask) -> None:
    user = own()
    price(owner, "NIFTY50", 25000, 24750)
    price(owner, "INFY", 1500, 1450)
    price(owner, "HDFCBANK", 1000, 1010)
    made = ask(user)
    assert made["market"]["says"] == \
        "The Nifty 50 fell 1.00% on Thu 24 Dec 2026 and closed at 24,750.00."  # fmt: skip
    assert made["market"]["day"] == LAST and made["market"]["status"] == "ok"
    money = made["money"]
    # 10 x -50 and 20 x +10.
    assert (money["change"], money["value"]) == (-300, 34700)
    assert money["change_percent"] == round(-30000 / 35000, 2)
    assert money["says"] == "Your 2 holdings lost ₹300 (0.86%) on Thu 24 Dec 2026."
    assert [(m["symbol"], m["change"]) for m in money["movers"]] == [
        ("INFY", -500),
        ("HDFCBANK", 200),
    ]
    assert (money["since"], money["day"]) == (BEFORE, LAST)


def test_a_share_without_both_days_is_named_and_not_counted(owner, own, ask) -> None:
    user = own()
    price(owner, "INFY", 1500, 1530)
    price(owner, "HDFCBANK", 1000, days=(BEFORE,))
    money = ask(user)["money"]
    assert money["change"] == 300 and money["status"] == "partial"
    assert money["says"].startswith("1 of your 2 holdings gained ₹300")
    assert [x["name"] for x in money["not_counted"]] == ["HDFCBANK"]
    assert "Thu 24 Dec 2026" in money["not_counted"][0]["why"]


def test_the_move_of_a_week_is_not_told_as_that_of_a_day(owner, own, ask) -> None:
    user, week = own(), LAST - timedelta(6)
    for name in ("NIFTY50", "INFY", "HDFCBANK"):
        price(owner, name, 100, 96, days=(week, LAST))
    made = ask(user)
    assert made["market"]["change_percent"] is None and made["market"]["status"] == "partial"
    assert "The close of the day before is not saved" in made["market"]["says"]
    assert made["money"]["change"] is None
    assert "its closing price of Wed 23 Dec 2026 is not saved" in str(made["money"]["not_counted"])


def test_the_index_has_its_own_two_days(owner, own, ask) -> None:
    user = own()
    price(owner, "NIFTY50", 100, 102, days=(date(2026, 12, 21), date(2026, 12, 22)))
    price(owner, "INFY", 1500, 1500)
    made = ask(user)["market"]
    assert made["says"].startswith("The Nifty 50 rose 2.00% on Tue 22 Dec 2026")
    assert made["status"] == "stale"


def test_two_sources_are_never_mixed_in_one_move(owner, own, ask) -> None:
    """The exchange has only the last day, Yahoo both: the move is Yahoo's alone."""
    user = own(holdings=HOLDINGS[:1])
    price(owner, "INFY", 1500, 1530)
    price(owner, "INFY", 1600, source="nse_files", days=(LAST,))
    assert ask(user)["money"]["change"] == 300


def test_shares_after_a_bonus_count_as_on_the_page_of_the_portfolio(owner, own, ask) -> None:
    user = own(holdings=HOLDINGS[:1])
    split(owner, "INFY", date(2026, 12, 15), kind="bonus")
    price(owner, "INFY", 750, 760)
    money = ask(user)["money"]
    assert money["change"] == 200  # 20 shares now, not 10.
    assert any("10 shares count as 20" in n for n in money["notes"])


@pytest.mark.parametrize("account, change", [("AB1234", 110), ("", None)])
def test_a_bonus_is_worked_out_for_the_account_over_all_portfolios(
    owner, own, ask, account, change
) -> None:
    rows = [{"symbol": "INFY", "quantity": 5, "average_cost": 1400, "account": account}]
    user = own(holdings=rows, name="One")
    own(holdings=rows, name="Two")
    split(owner, "INFY", date(2026, 12, 15), 1.1, kind="bonus")
    price(owner, "INFY", 750, 760)
    money = ask(user)["money"]
    # Five and five shares of one account become eleven. Of no named account nobody knows.
    assert money["change"] == change, money
    assert (change is None) == ("not worked out" in str(money["notes"]))


def test_a_split_between_the_two_days_is_no_loss(owner, own, ask) -> None:
    user = own()
    split(owner, "INFY", LAST)
    price(owner, "INFY", 1500, 751)
    price(owner, "HDFCBANK", 1000, 1000)
    money = ask(user)["money"]
    assert money["change"] == 0
    assert "split or bonus on that day" in money["not_counted"][0]["why"]


def test_a_jump_that_nobody_explains_is_shown_and_not_summed(owner, own, ask) -> None:
    user = own(holdings=HOLDINGS[:1])
    price(owner, "INFY", 1500, 750)
    money = ask(user)["money"]
    assert money["change"] is None and "₹1,500 to ₹750" in money["not_counted"][0]["why"]


def test_a_plan_is_not_your_money(owner, own, ask, monkeypatch) -> None:
    user = own()
    price(owner, "INFY", 1500, 1450)
    real = saved.store.listed
    monkeypatch.setattr(saved.store, "listed", lambda c: [p | {"plan": True} for p in real(c)])
    assert ask(user)["money"] is None


def test_a_price_of_today_does_not_count_before_the_day_is_over(owner, own, ask) -> None:
    user = own(holdings=HOLDINGS[:1])
    days = (date(2026, 12, 22), BEFORE, LAST)
    price(owner, "INFY", 1400, 1500, 1450, days=days)
    noon = ask(user, NOW.replace(hour=12))
    assert (noon["money"]["day"], noon["money"]["change"]) == (BEFORE, 1000)


# The rules


def test_old_prices_come_first_and_everything_says_so(owner, own, ask) -> None:
    user = own()
    price(owner, "NIFTY50", 25000, 24750)
    price(owner, "INFY", 1500, 1450)
    made = ask(user, NOW + timedelta(14))
    assert made["look_at"][0]["rule"] == "old_data"
    assert made["market"]["status"] == made["money"]["status"] == "stale"


def test_a_day_that_may_have_been_a_holiday_is_a_doubt(owner, own, ask, monkeypatch) -> None:
    user = own()
    price(owner, "INFY", 1500, 1450)
    assert _why(ask(user, NOW + timedelta(2)), "old_data") == ""  # Christmas is in the list.
    monkeypatch.setattr(saved.calendar, "_listed", lambda *_: ({}, set(), set()))
    made = ask(user, NOW + timedelta(2))
    assert not _looks(made, "old_data")
    assert "holidays is not saved" in _why(made, "old_data")


def test_a_holding_over_your_limit(owner, own, ask) -> None:
    user = own(limits=[{"what": "one_holding", "most": "50"}])
    price(owner, "INFY", 1500, 1500)
    price(owner, "HDFCBANK", 1000, 1000)
    (look,) = _looks(ask(user), "over_limit")
    assert look["figure"] == {"label": "Part of Main", "value": 57.14, "unit": "%"}
    assert look["limit"] == "every single holding: at most 50%"
    assert look["brings"] == {"portfolio": "Main"} and look["day"] == LAST


def test_the_limit_of_your_account_counts_too(owner, own, ask) -> None:
    user = own()
    set_limits(owner, user, most_position="14")
    price(owner, "INFY", 1500, 1500)
    price(owner, "HDFCBANK", 1000, 1000)
    made = ask(user)
    assert [x["title"] for x in _looks(made, "over_limit")] == [
        "HDFCBANK is above your limit for one share",
        "INFY is above your limit for one share",
    ]
    assert _looks(made, "over_limit")[0]["figure"]["value"] == 20


def test_a_limit_that_you_left_empty_is_not_said_to_be_set_by_you(owner, own, ask) -> None:
    user = own()
    set_limits(owner, user)
    price(owner, "INFY", 1500, 1500)
    price(owner, "HDFCBANK", 1100, 1100)
    (look,) = _looks(ask(user), "over_limit")
    assert "The usual limit counts here: at most 20%." in look["why"]
    assert "You set" not in look["why"] and look["limit"] == "at most 20% (the usual value)"


def test_a_limit_with_an_unknown_value_is_never_called_kept(owner, own, ask) -> None:
    user = own(limits=[{"what": "one_holding", "most": "50"}])
    price(owner, "INFY", 1500, 1500)
    made = ask(user)
    assert not _looks(made, "over_limit")
    assert "no value of" in _why(made, "over_limit")


def test_without_any_limit_it_says_so(owner, own, ask) -> None:
    assert "saved no limits" in _why(ask(own()), "over_limit")


@pytest.mark.parametrize(
    ("close", "short", "title"),
    [(92, False, "ITC closed near your stop"), (95, False, None), (90, False, "at your stop"),
     (88, False, "past your stop"), (88, True, "near your stop"), (92, True, "past your stop")],
)  # fmt: skip
def test_a_stop(owner, me, ask, close, short, title) -> None:
    position(owner, me, "ITC", short=short)
    price(owner, "ITC", 93, close)
    found = _looks(ask(me), "near_stop")
    assert len(found) == (title is not None)
    if title:
        assert title in found[0]["title"]
        assert found[0]["limit"] == "your stop of ₹90"


def test_a_stop_from_before_a_split_is_not_compared(owner, me, ask) -> None:
    position(owner, me, "ITC", stop=180)
    split(owner, "ITC", date(2026, 12, 1))
    price(owner, "ITC", 93, 92)
    made = ask(me)
    assert not _looks(made, "near_stop") and "split or bonus" in _why(made, "near_stop")


def test_a_position_without_a_stop_or_a_price_is_named(owner, me, ask) -> None:
    position(owner, me, "ITC", stop=None)
    position(owner, me, "SBIN")
    said = _why(ask(me), "near_stop")
    assert "ITC has no stop" in said and "No closing price of SBIN" in said


def test_an_older_price_of_one_share_is_named(owner, me, ask) -> None:
    """INFY has a price of today. That says nothing about ITC, whose price is ten days old."""
    position(owner, me, "ITC")
    price(owner, "INFY", 1500, 1500)
    price(owner, "NIFTY50", 100, 100)
    price(owner, "ITC", 95, days=(LAST - timedelta(10),))
    position(owner, me, "INFY", stop=1000)
    made = ask(me)
    assert "ITC (Mon 14 Dec 2026)" in _why(made, "old_data")
    assert "price of ITC is of Mon 14 Dec 2026" in _why(made, "near_stop")


def test_results_within_your_own_days(owner, own, ask) -> None:
    user = own()
    set_limits(owner, user, event_days=3)
    dates_listed(owner)
    told(owner, "INFY", LAST + timedelta(3))
    told(owner, "HDFCBANK", LAST + timedelta(4))
    told(owner, "TCS", LAST + timedelta(1))
    (look,) = _looks(ask(user), "results_ahead")
    assert look["title"] == "INFY gives results soon" and look["figure"]["value"] == 3
    assert look["limit"] == "look twice when results are due within 3 days (the usual value)"


def test_without_a_list_of_dates_nobody_says_that_nothing_is_ahead(owner, own, ask) -> None:
    assert "No list of company dates" in _why(ask(own()), "dates_ahead")


def test_a_dividend_ahead_says_why_the_price_will_be_lower(owner, own, ask) -> None:
    user = own()
    dates_listed(owner)
    told(owner, "INFY", LAST + timedelta(5), "dividend")
    (look,) = _looks(ask(user), "dividend_ahead")
    assert "for this reason alone" in look["why"]


TRADES = [{"day": "2026-01-05", "side": "buy", "symbol": "INFY", "quantity": "10",
           "price": "1400"}]  # fmt: skip


def test_the_day_from_which_a_gain_is_taxed_less(owner, own, ask) -> None:
    user = own(holdings=HOLDINGS[:1], trades=TRADES)
    price(owner, "INFY", 1500, 1500)
    (look,) = _looks(ask(user), "tax_from")
    # Held for more than twelve months: the day after the same day a year later.
    assert look["day"] == date(2027, 1, 6)
    assert look["figure"]["value"] == 1000
    assert "12.5%" in look["why"] and "20%" in look["why"] and "not tax advice" in look["why"]
    assert look["brings"]["bought"] == "2026-01-05"


@pytest.mark.parametrize("close", [1400, 1300])
def test_without_a_gain_there_is_nothing_that_is_taxed_less(owner, own, ask, close) -> None:
    user = own(holdings=HOLDINGS[:1], trades=TRADES)
    price(owner, "INFY", close, close)
    assert not _looks(ask(user), "tax_from")


def test_a_gold_fund_is_not_taxed_like_a_share(owner, me, ask) -> None:
    owner.execute("INSERT INTO market.instruments "
                  "(source, market, symbol, name, kind, currency) "
                  "VALUES ('yahoo', 'IN', 'GOLDBEES', 'Gold fund', 'etf', 'INR'), "
                  "('yahoo', 'IN', 'INFY', 'Infosys', 'share', 'INR') "
                  "ON CONFLICT DO NOTHING")  # fmt: skip
    for name in ("GOLDBEES", "INFY"):
        position(owner, me, name, opened_on=date(2026, 1, 5))
        price(owner, name, 200, 200)
    made = ask(me)
    assert [x["brings"]["symbol"] for x in _looks(made, "tax_from")] == ["INFY"]
    assert "How a gain on GOLDBEES is taxed depends on" in _why(made, "tax_from")


def test_a_share_without_a_price_is_named_for_the_tax_too(owner, own, ask) -> None:
    user = own(holdings=HOLDINGS[:1], trades=TRADES)
    assert "No closing price of INFY" in _why(ask(user), "tax_from")


def test_trades_that_do_not_explain_the_holding_are_not_used(owner, own, ask) -> None:
    user = own(holdings=HOLDINGS[:1], trades=[{**TRADES[0], "quantity": "4"}])
    price(owner, "INFY", 1500, 1500)
    made = ask(user)
    assert not _looks(made, "tax_from") and "INFY" in _why(made, "tax_from")


def test_at_most_three_and_the_others_are_named(owner, me, ask) -> None:
    for n in range(5):
        position(owner, me, f"SHARE{n}")
        price(owner, f"SHARE{n}", 93, 91 - n / 2)
    made = ask(me)
    assert [x["title"] for x in made["look_at"]] == [
        "SHARE4 closed past your stop", "SHARE3 closed past your stop",
        "SHARE2 closed at your stop"]  # fmt: skip
    assert len(made["more"]) == 2


# Words, people, speed


def _texts(value) -> list[str]:
    if isinstance(value, dict):
        return [t for k, v in value.items() if k not in ("brings", "opens") for t in _texts(v)]
    if isinstance(value, list):
        return [t for v in value for t in _texts(v)]
    return [value] if isinstance(value, str) else []


def test_no_word_of_advice_in_any_text(owner, own, ask, web) -> None:
    user = own(limits=[{"what": "one_holding", "most": "50"}], trades=TRADES)
    set_limits(owner, user, most_position="14")
    dates_listed(owner)
    told(owner, "INFY", LAST + timedelta(1))
    told(owner, "INFY", LAST + timedelta(1), "dividend")
    position(owner, user, "ITC")
    for symbol, close in (("NIFTY50", 25000), ("INFY", 1500), ("HDFCBANK", 1000), ("ITC", 91)):
        price(owner, symbol, close, close)
    made = ask(user)
    looks = [*made["look_at"], *made["more"]]
    assert {x["rule"] for x in looks} == set(ORDER) - {"old_data", "past_stop"}
    first, others, _ = rules.check(saved.read(web, user, NOW))
    words = " ".join(_texts([made, [x.shown() for x in (*first, *others)]]))
    assert not re.search(r"\b(buy|sell|sold|bought|should|recommend|target)\b", words, re.I)


def test_every_way_out_is_a_service_with_these_boxes(owner, own, ask) -> None:
    from finbuzz.services.registry import get

    user = own(limits=[{"what": "one_holding", "most": "50"}], trades=TRADES)
    dates_listed(owner)
    told(owner, "INFY", LAST + timedelta(1))
    position(owner, user, "ITC")
    for symbol, close in (("INFY", 1500), ("HDFCBANK", 1000), ("ITC", 91)):
        price(owner, symbol, close, close)
    made = ask(user)
    for look in (*made["look_at"], *made["more"]):
        held = get(look["opens"])
        assert held is not None, look["opens"]
        held.takes.model_validate(look["brings"])


def test_a_tester_sees_no_closed_price(owner, asha, ask, market) -> None:  # noqa: F811
    owner.execute("UPDATE auth.users SET user_class = 'tester'")
    user = user_of(owner, "asha@example.com")
    position(owner, user, "ITC")
    price(owner, "NIFTY50", 25000, 24750)
    price(owner, "ITC", 93, 91)
    told(owner, "ITC", LAST + timedelta(1))
    made = ask(user)
    assert made["look_at"] == [] and made["market"]["value"] is None
    assert not re.search(r"24,?750|\b91\b", str(made))
    assert "only to the owner" in made["market"]["says"]
    assert {"old_data", "near_stop", "dates_ahead"} <= {x["rule"] for x in made["not_looked_at"]}


def test_nothing_of_another_person(owner, own, ask, ravi) -> None:
    user = own(limits=[{"what": "one_holding", "most": "50"}])
    position(owner, user, "ITC")
    price(owner, "INFY", 1500, 1450)
    price(owner, "ITC", 93, 91)
    # There is one founder only, and Ravi sees all prices when it is Ravi.
    owner.execute("UPDATE auth.users SET user_class = 'tester' WHERE id = %s", (user.id,))
    owner.execute("UPDATE auth.users SET user_class = 'founder' WHERE email = 'ravi@example.com'")
    made = ask(user_of(owner, "ravi@example.com"))
    assert made["money"] is None and made["look_at"] == [] and made["waiting"] == []
    assert "ITC" not in str(made) and made["since"] == []


def test_what_was_done_what_waits_and_what_is_being_renewed(owner, me, ask, web) -> None:
    def run(kind, title, status, hours, ref="", payload=None, reason=""):
        return owner.execute(
            "INSERT INTO runs (tenant_id, user_id, kind, ref, title, privacy, status, reason, "
            "created_at, finished_at, result) VALUES (%s, %s, %s, %s, %s, 'personal', %s, %s, %s, "
            "%s, %s) RETURNING id",
            (me.tenant_id, me.id, kind, ref, title, status, reason, NOW - timedelta(hours=hours),
             NOW - timedelta(hours=hours) if status in ("done", "failed") else None,
             Jsonb({"payload": payload}) if payload else None),
        ).fetchone()[0]  # fmt: skip

    run(
        "gym",
        "Look at my shares",
        "done",
        5,
        payload={"text": "Your shares fell 1.2% today. More follows."},
    )
    run("workflow", "Morning", "failed", 6, reason="the prices did not come")
    run("gym", "Long ago", "done", 60, payload={"text": "Old."})
    run("service", "By hand", "done", 2, ref="data.rule", payload={"headline": "x"})
    run("service", "Board", "queued", 0, ref="market.board")
    held = run("service", "Save", "paused", 1, ref="portfolio.save")
    with web.space(me.tenant_id) as conn:
        approvals.request(conn, me.tenant_id, "portfolio.save", "Save 2 holdings?",
                          {"name": "Main"}, held)  # fmt: skip
    made = ask(me)
    assert [(x["title"], x["kind"], x["says"]) for x in made["since"]] == [
        ("Look at my shares", "gym", "Your shares fell 1.2% today."),
        ("Morning", "workflow", "the prices did not come"),
    ]  # fmt: skip
    assert made["since"][1]["state"] == "Failed"
    assert [w["says"] for w in made["waiting"]] == ["Save 2 holdings?"]
    assert made["renewing"][0]["what"] == "Before-the-bell board"


def test_the_page_asks_no_source_and_starts_nothing(owner, asha, market) -> None:  # noqa: F811
    before = owner.execute("SELECT count(*) FROM market.requests").fetchone()
    runs = owner.execute("SELECT count(*) FROM runs").fetchone()
    reply = asha.get("/api/today")
    assert reply.status_code == 200, reply.text
    assert owner.execute("SELECT count(*) FROM market.requests").fetchone() == before
    assert owner.execute("SELECT count(*) FROM runs").fetchone() == runs


def test_nobody_reads_it_without_signing_in(client) -> None:
    assert client.get("/api/today").status_code == 401


def test_the_rules_stand_in_an_order() -> None:
    assert rules.MOST == 3 and {"old_data", "near_stop", "over_limit", "tax_from"} <= set(RULES)
    assert set(RULES) - {"dates_ahead"} <= set(ORDER)


@pytest.mark.parametrize(
    ("run", "title", "says"),
    [
        ({"text": "**Put in ₹12,304 each month** to reach ₹12,00,000 [r1]. **If** more [r1, r3]."},
         "I want a fund.", "Put in ₹12,304 each month to reach ₹12,00,000."),
        ({"text": "## Answer\n\n**Limits and usual marks** [r1, r3]\n- Broken: 2. Kept: 1."},
         "I want a fund.", "Broken: 2."),
        ({"headline": "**Put in ₹1** a month [r1]. If ret…", "text": "**Put in ₹1** a month [r1]."},
         "I want a fund.", "Put in ₹1 a month."),
        ({"mission": "portfolio-health", "headline": "It holds 8 shares."},
         "The health of my portfolio", "It holds 8 shares."),
        ({"has_answer": False, "status": "cancelled", "reason": "no key"}, "I want a fund.", ""),
        ({"has_answer": False, "status": "failed", "reason": "It broke."}, "I want a fund.",
         "It broke."),
    ],
)  # fmt: skip
def test_what_an_agent_did_is_said_in_plain_words(run, title, says) -> None:
    whole = {"title": "I want a fund. Then save it.", "mission": None, "has_answer": True,
             "status": "done", "headline": None, "text": None, "reason": ""} | run  # fmt: skip
    assert (page._asked(whole), page._said(whole)) == (title, says)
