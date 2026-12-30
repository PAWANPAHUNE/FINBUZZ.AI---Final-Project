"""Saved strategies, tries, the held-back period and the tables of part 11, in a real database."""

from __future__ import annotations

import threading
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal as D
from types import SimpleNamespace
from uuid import uuid4

import psycopg
import pytest

from finbuzz.core.contracts import Rights, SourceRef
from finbuzz.core.db import Database
from finbuzz.core.identity import User
from finbuzz.data import rulebook
from finbuzz.harness import approvals
from finbuzz.quant import spec, store
from finbuzz.quant.spec import digest, with_params
from finbuzz.services.kit import OWN, CannotDo

from .conftest import member

TABLES = [
    "strategies", "strategy_versions", "quant_tries", "quant_holdouts", "quant_holdout_looks",
    "quant_models", "practice_accounts", "practice_mandates", "practice_orders", "practice_fills",
    "practice_cash", "practice_actions", "practice_days", "practice_tickets",
]  # fmt: skip
START, END = date(2020, 1, 1), date(2022, 12, 30)
DAYS = [START + timedelta(n) for n in range(500)]


def rules(**changed: object) -> spec.Strategy:
    return spec.build({
        "id": "dips", "title": "Dips", "market": "IN", "universe": {"index": "NIFTY50"},
        "params": {"days": 20}, "enter": "close < sma(close, days)", "exit": {"after_days": 5},
        "size": {"weight_percent": 10}, "limits": {"positions": 5, "most_in_one_percent": 20},
        "costs": {"broker": {"percent": 0.03, "most": 20}},
    } | changed)  # fmt: skip


@pytest.fixture
def ravi(settings, owner) -> User:
    return member(settings, owner, "ravi@example.com")


@pytest.fixture
def conn(db, founder):
    with db.space(founder.tenant_id) as held:
        yield held


def tried(conn, key: str, version: dict | None, sharpe: float | None = 0.05, **more) -> dict:
    given = {"kind": "test", "params": {}, "start": START, "end": END, "returns_file": None,
             "run_id": None, "summary": {"sharpe_day": sharpe, "trades": 7}} | more  # fmt: skip
    return store.count_try(conn, key, version and version["id"], **given)


def refused(conn, query: str, *values: object, error: type = psycopg.Error) -> str:
    """The database says no, and the transaction goes on."""
    with pytest.raises(error) as caught, conn.transaction():
        conn.execute(query, values)
    return str(caught.value)


# Strategies


def test_the_same_rules_are_saved_once_and_read_back_whole(conn) -> None:
    first = store.save_version(conn, "My dips", rules(), "you", note="first")
    again = store.save_version(conn, " my DIPS ", rules(), "designer", note="second")
    assert again == first and (first["version"], first["name"]) == (1, "My dips")
    second = store.save_version(conn, "My dips", with_params(rules(), days=50), "tune", first["id"])
    assert (second["version"], second["parent_id"]) == (2, first["id"])
    row, back = store.read_version(conn, second["id"])
    assert back == with_params(rules(), days=50) and row["digest"] == digest(back)
    assert back.costs.broker.percent == D("0.03")
    assert [v["version"] for v in store.versions(conn, "my dips")] == [1, 2]
    [held] = store.names(conn)
    assert (held["name"], held["version"], held["title"]) == ("My dips", 2, "Dips")


def test_a_dropped_strategy_leaves_the_list_and_keeps_its_history(conn) -> None:
    first = store.save_version(conn, "My dips", rules(), "you")
    tried(conn, "a", first)
    assert store.drop(conn, "MY DIPS")["is_gone"]
    assert store.names(conn) == [] and store.tries(conn) == 1
    assert len(store.versions(conn, "My dips")) == 1
    assert store.save_version(conn, "My dips", rules(), "you")["id"] == first["id"]
    assert len(store.names(conn)) == 1


def test_what_is_not_there_is_said(conn) -> None:
    for ask in (
        lambda: store.versions(conn, "None"), lambda: store.drop(conn, "None"),
        lambda: store.read_version(conn, uuid4()),
        lambda: store.save_version(conn, "  ", rules(), "you"),
        lambda: store.save_version(conn, "x" * 121, rules(), "you"),
    ):  # fmt: skip
        with pytest.raises(CannotDo):
            ask()


def test_a_saved_version_is_never_changed(conn) -> None:
    row = store.save_version(conn, "My dips", rules(), "you")
    for query in ("UPDATE strategy_versions SET note = 'x'", "DELETE FROM strategy_versions",
                  "UPDATE strategies SET name = 'x'"):  # fmt: skip
        refused(conn, query, error=psycopg.errors.InsufficientPrivilege)
    # Someone at the database itself cannot slip in other rules either.
    conn.execute(
        "INSERT INTO strategy_versions (tenant_id, strategy_id, version, spec, digest, made_by) "
        "SELECT tenant_id, strategy_id, 9, spec || '{\"enter\": \"close > open\"}', %s, 'you' "
        "FROM strategy_versions", ("0" * 64,),
    )  # fmt: skip
    forged = conn.execute("SELECT id FROM strategy_versions WHERE version = 9").fetchone()
    with pytest.raises(RuntimeError, match="not what was saved"):
        store.read_version(conn, forged["id"])
    assert store.read_version(conn, row["id"])[1] == rules()


def test_two_programs_that_save_at_once_make_two_versions(db, founder) -> None:
    faults: list[Exception] = []

    def save(days: int) -> None:
        try:
            with db.space(founder.tenant_id) as own:
                store.save_version(own, "Same", with_params(rules(), days=days), "tune")
        except Exception as problem:
            faults.append(problem)

    threads = [threading.Thread(target=save, args=(20 + n % 3,)) for n in range(9)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
    assert faults == []
    with db.space(founder.tenant_id) as own:
        assert [v["version"] for v in store.versions(own, "Same")] == [1, 2, 3]


# Tries


def test_every_try_counts_and_the_same_one_only_once(conn) -> None:
    dips = store.save_version(conn, "Dips", rules(), "you")
    other = store.save_version(conn, "Other", rules(id="other"), "you")
    first = tried(conn, "run1:1", dips, 0.10)
    assert tried(conn, "run1:1", dips, 0.99) == first and first["summary"]["sharpe_day"] == 0.10
    tried(conn, "run1:2", dips, 0.20, kind="tune", params={"days": 30})
    tried(conn, "run2:1", other, 0.40)
    tried(conn, "run3:1", dips, None)
    tried(conn, "run4:1", None, kind="study", summary={"p": 0.2})
    tried(conn, "run5:1", other, 0.30, family="dips")
    assert (store.tries(conn), store.tries(conn, "dips"), store.tries(conn, "other")) == (6, 4, 1)
    assert store.tries(conn, "study") == 1 and store.tries(conn, "nobody") == 0
    assert store.spread_of_tries(conn, "dips") == pytest.approx(0.1)
    assert store.spread_of_tries(conn) == pytest.approx(0.12909944)
    with pytest.raises(ValueError, match="two tries"):
        store.spread_of_tries(conn, "other")


def test_a_try_without_its_ratio_or_its_strategy_is_refused(conn) -> None:
    dips = store.save_version(conn, "Dips", rules(), "you")
    for wrong in ({"summary": {"sharpe": 1.2}}, {"summary": {"sharpe_day": "high"}}):
        with pytest.raises(ValueError):
            tried(conn, "x", dips, **wrong)
    # A ratio that is no number is one nobody knows.
    assert tried(conn, "nan", dips, float("nan"))["summary"]["sharpe_day"] is None
    with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
        tried(conn, "y", None)
    with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
        tried(conn, "z", dips, start=END, end=START)
    refused(conn, "DELETE FROM quant_tries", error=psycopg.errors.InsufficientPrivilege)


# The held-back period


def test_the_held_back_period_is_fixed_the_first_time(conn) -> None:
    dips = store.save_version(conn, "Dips", rules(), "you")
    held = store.holdout(conn, dips["strategy_id"], DAYS)
    assert held == (DAYS[400], DAYS[499])
    assert store.holdout(conn, dips["strategy_id"], DAYS[:100]) == held
    assert store.holdout(conn, dips["strategy_id"], []) == held
    other = store.save_version(conn, "Other", rules(id="other"), "you")
    with pytest.raises(CannotDo, match="at least 50"):
        store.holdout(conn, other["strategy_id"], DAYS[:49])
    assert store.holdout(conn, other["strategy_id"], DAYS[:50][::-1]) == (DAYS[40], DAYS[49])


def test_only_the_first_look_is_a_first_look(conn) -> None:
    dips = store.save_version(conn, "Dips", rules(), "you")
    tuned = store.save_version(conn, "Dips", with_params(rules(), days=30), "tune")
    where, (first, last) = dips["strategy_id"], store.holdout(conn, dips["strategy_id"], DAYS)
    tried(conn, "before", dips, end=DAYS[399], start=DAYS[0])
    looks = [tried(conn, f"look{n}", v, kind="holdout", start=first, end=last)
             for n, v in enumerate((dips, tuned, dips))]  # fmt: skip
    assert store.look_at_holdout(conn, where, dips["id"], looks[0]["id"])
    assert not store.look_at_holdout(conn, where, tuned["id"], looks[1]["id"])
    assert not store.look_at_holdout(conn, where, dips["id"], looks[2]["id"])
    # A run that was stopped and goes on hears the same again.
    assert store.look_at_holdout(conn, where, dips["id"], looks[0]["id"])
    assert conn.execute("SELECT count(*) AS n FROM quant_holdout_looks").fetchone()["n"] == 3


def first_look(conn, name: str, strategy: spec.Strategy, days: list[date] = DAYS) -> bool:
    version = store.save_version(conn, name, strategy, "you")
    first, last = store.holdout(conn, version["strategy_id"], days)
    look = tried(conn, f"look {name}", version, kind="holdout", start=first, end=last)
    return store.look_at_holdout(conn, version["strategy_id"], version["id"], look["id"])


def test_a_copy_under_another_name_is_no_new_strategy(conn) -> None:
    assert first_look(conn, "Dips", rules())
    assert not first_look(conn, "Copy", rules())
    assert not first_look(conn, "Other title", rules(title="Something new"))
    assert not first_look(conn, "Other id", rules(id="new", title="Something new"))
    # The same family with one number changed is a strategy that was tuned.
    assert not first_look(conn, "Tuned", with_params(rules(), days=50))
    # Other rules under an id of their own are new, and so are days that nobody saw.
    assert first_look(conn, "Rises", rules(id="rises", enter="close > sma(close, days)"))
    later = [END + timedelta(n) for n in range(1, 101)]
    assert first_look(conn, "Later days", rules(), later)


def test_a_look_belongs_to_a_try_over_the_held_back_days(conn) -> None:
    dips = store.save_version(conn, "Dips", rules(), "you")
    tuned = store.save_version(conn, "Dips", with_params(rules(), days=30), "tune")
    other = store.save_version(conn, "Rises", rules(id="rises"), "you")
    first, last = store.holdout(conn, dips["strategy_id"], DAYS)
    store.holdout(conn, other["strategy_id"], DAYS)
    good = tried(conn, "good", dips, kind="holdout", start=first, end=last)
    early = tried(conn, "early", dips, start=DAYS[0], end=first - timedelta(1))
    for strategy, version, held in (
        (dips, tuned, good), (other, dips, good), (other, other, good), (dips, dips, early),
    ):  # fmt: skip
        with pytest.raises(ValueError, match="no try"):
            store.look_at_holdout(conn, strategy["strategy_id"], version["id"], held["id"])


def test_days_that_an_earlier_test_ran_over_were_seen(conn) -> None:
    dips = store.save_version(conn, "Dips", rules(), "you")
    tried(conn, "long", dips, start=DAYS[0], end=DAYS[450])
    first, last = store.holdout(conn, dips["strategy_id"], DAYS)
    look = tried(conn, "look", dips, kind="holdout", start=first, end=last)
    assert not store.look_at_holdout(conn, dips["strategy_id"], dips["id"], look["id"])


def test_a_look_waits_for_an_earlier_try_that_is_not_saved_yet(db, founder) -> None:
    """Otherwise both would be told that they are the first."""
    with db.space(founder.tenant_id) as own:
        dips = store.save_version(own, "Dips", rules(), "you")
        first, last = store.holdout(own, dips["strategy_id"], DAYS)
    seen: list[bool] = []

    def look(own, key: str) -> bool:
        row = tried(own, key, dips, kind="holdout", start=first, end=last)
        return store.look_at_holdout(own, dips["strategy_id"], dips["id"], row["id"])

    def late() -> None:
        with db.space(founder.tenant_id) as other:
            seen.append(look(other, "late"))

    second = threading.Thread(target=late)
    with db.space(founder.tenant_id) as own:
        tried(own, "early", dips, kind="holdout", start=first, end=last)
        second.start()
        second.join(0.5)
        assert seen == []
        assert look(own, "early")
    second.join(30)
    assert seen == [False]


# Other people


def test_a_second_user_reads_nothing_and_shares_nothing(settings, db, founder, ravi) -> None:
    with db.space(founder.tenant_id) as own:
        dips = store.save_version(own, "Dips", rules(), "you")
        tried(own, "one", dips)
        store.holdout(own, dips["strategy_id"], DAYS)
        held = fill_all(own, dips)
    about = {"account_id": str(held["id"]), "version_id": str(dips["id"]),
             "ends_on": END.isoformat(), "most_order_value": 1000}  # fmt: skip
    asked = say_yes(settings, db, founder, about)
    with db.space(founder.tenant_id) as own:
        approvals.use(own, asked, "practice.mandate", about)
        own.execute(MANDATE, (held["id"], dips["id"], asked, END, 1000))
        for table in TABLES:
            assert own.execute(f"SELECT 1 FROM {table}").fetchone(), table
    with db.space(ravi.tenant_id) as other:
        for table in TABLES:
            assert other.execute(f"SELECT 1 FROM {table}").fetchone() is None, table
        assert store.names(other) == [] and store.tries(other) == 0
        with pytest.raises(CannotDo):
            store.read_version(other, dips["id"])
        # The same name, rules and key are free for somebody else.
        theirs = store.save_version(other, "Dips", rules(), "you")
        assert theirs["id"] != dips["id"] and tried(other, "one", theirs)["key"] == "one"
        # A row cannot point at another space, although the database could see it there.
        refused(other, "INSERT INTO quant_tries (tenant_id, key, version_id, family, kind, "
                "start_day, end_day, summary) VALUES (current_tenant(), 'x', %s, 'f', 'test', "
                "%s, %s, '{\"sharpe_day\": 1}')", dips["id"], START, END,
                error=psycopg.errors.ForeignKeyViolation)  # fmt: skip
        with pytest.raises(psycopg.errors.ForeignKeyViolation), other.transaction():
            store.holdout(other, dips["strategy_id"], DAYS)


def test_the_web_app_reads_and_only_the_worker_writes(settings, db, founder) -> None:
    with db.space(founder.tenant_id) as own:
        store.save_version(own, "Dips", rules(), "you")
    web = Database(settings.app_url)
    web.open()
    try:
        with web.space(founder.tenant_id) as own:
            assert len(store.names(own)) == 1
            for table in TABLES:
                own.execute(f"SELECT * FROM {table}")
                refused(own, f"INSERT INTO {table} DEFAULT VALUES",
                        error=psycopg.errors.InsufficientPrivilege)  # fmt: skip
                refused(own, f"DELETE FROM {table}", error=psycopg.errors.InsufficientPrivilege)
    finally:
        web.close()


# The practice account's own guards


def account(conn, key: str = "a") -> dict:
    return conn.execute(
        "INSERT INTO practice_accounts (tenant_id, key, name, market, kind, opening_cash, "
        "opened_on) VALUES (current_tenant(), %s, %s, 'IN', 'own', 500000, %s) RETURNING *",
        (key, f"Account {key}", START),
    ).fetchone()


OF_A_STRATEGY = (
    "INSERT INTO practice_orders (tenant_id, account_id, version_id, key, symbol, market, segment, "
    "side, quantity, kind, first_day, last_day, state) VALUES (current_tenant(), %s, %s, %s, "
    "'INFY', 'IN', 'delivery', 'buy', 10, 'market', %s, %s, %s) RETURNING *"
)
ORDER = (
    "INSERT INTO practice_orders (tenant_id, account_id, key, symbol, market, segment, side, "
    "quantity, kind, first_day, last_day, state) VALUES (current_tenant(), %s, %s, 'INFY', 'IN', "
    "'delivery', 'buy', 10, 'market', %s, %s, %s) RETURNING *"
)
FILL = (
    "INSERT INTO practice_fills (tenant_id, order_id, day, quantity, price, charges_total) "
    "VALUES (current_tenant(), %s, %s, %s, 1500.05, 12.34) RETURNING *"
)
CASH = (
    "INSERT INTO practice_cash (tenant_id, account_id, day, kind, amount, usable_from, key) "
    "VALUES (current_tenant(), %s, %s, %s, %s, %s, %s) RETURNING *"
)
MANDATE = (
    "INSERT INTO practice_mandates (tenant_id, account_id, version_id, approval_id, ends_on, "
    "most_order_value) VALUES (current_tenant(), %s, %s, %s, %s, %s) RETURNING *"
)


def order(conn, held: dict, key: str = "o", state: str = "open") -> dict:
    return conn.execute(ORDER, (held["id"], key, START, START + timedelta(3), state)).fetchone()


def say_yes(settings, db, user: User, about: dict, action: str = "practice.mandate"):
    """A person's click in the web app; no program can do it."""
    with db.space(user.tenant_id) as own:
        asked = approvals.request(own, user.tenant_id, action, "May it?", about)
    web = Database(settings.app_url)
    web.open()
    try:
        assert approvals.decide(web, user, asked, True)
    finally:
        web.close()
    return asked


def fill_all(conn, version: dict) -> dict:
    """One row in every table but the mandates, which need a person."""
    held = account(conn, "all")
    placed = order(conn, held, "all")
    conn.execute(FILL, (placed["id"], START, 10))
    conn.execute(CASH, (held["id"], START, "opening", 500000, START, "all"))
    values = {"account": held["id"], "day": START}
    for query in (
        "INSERT INTO practice_actions (tenant_id, account_id, symbol, ex_day, kind, value, key) "
        "VALUES (current_tenant(), %(account)s, 'INFY', %(day)s, 'split', 2, 'all')",
        "INSERT INTO practice_days (tenant_id, account_id, day, value, cash) "
        "VALUES (current_tenant(), %(account)s, %(day)s, 500000, 484000)",
        "INSERT INTO practice_tickets (tenant_id, account_id, key, condition, symbol, side, "
        "quantity, from_day) VALUES (current_tenant(), %(account)s, 'all', 'close > open', "
        "'TCS', 'buy', 10, %(day)s)",
        "INSERT INTO quant_models (tenant_id, name, kind, made_from, score, limits) "
        "VALUES (current_tenant(), 'Ranges', 'log-har', '{}', '{}', 'Size only')",
    ):
        conn.execute(query, values)
    row = tried(conn, "all", version, kind="holdout")
    store.look_at_holdout(conn, version["strategy_id"], version["id"], row["id"])
    return held


def test_a_mandate_rests_on_the_yes_to_exactly_its_values(settings, db, founder) -> None:
    with db.space(founder.tenant_id) as own:
        dips, held = store.save_version(own, "Dips", rules(), "you"), account(own)
    about = {"account_id": str(held["id"]), "version_id": str(dips["id"]),
             "ends_on": END.isoformat(), "most_order_value": 25000}  # fmt: skip
    asked = say_yes(settings, db, founder, about)
    wrong = say_yes(settings, db, founder, about, "risk.allow_orders")
    exact = (held["id"], dips["id"], asked, END, D(25000))
    with db.space(founder.tenant_id) as own:
        assert "yes of a person" in refused(own, MANDATE, *exact)  # Not used up yet.
        approvals.use(own, asked, "practice.mandate", about)
        approvals.use(own, wrong, "risk.allow_orders", about)
        for changed in (
            (*exact[:4], D(25001)), (*exact[:3], END + timedelta(1), exact[4]),
            (*exact[:2], wrong, *exact[3:]),
        ):  # fmt: skip
            assert "yes of a person" in refused(own, MANDATE, *changed)
        # Without a mandate a strategy places nothing. That it was refused may be written down.
        first = (held["id"], dips["id"], "one", START, START, "open")
        assert "needs a mandate" in refused(own, OF_A_STRATEGY, *first)
        own.execute(OF_A_STRATEGY, (held["id"], dips["id"], "no", START, START, "refused"))
        row = own.execute(MANDATE, exact).fetchone()
        refused(own, MANDATE, *exact, error=psycopg.errors.UniqueViolation)
        own.execute(OF_A_STRATEGY, first)
        own.execute(OF_A_STRATEGY, (held["id"], dips["id"], "last", END, END, "open"))
        # Not after its end, not in another account, not for another version.
        other, after = account(own, "b"), END + timedelta(1)
        tuned = store.save_version(own, "Dips", with_params(rules(), days=30), "tune")
        for account_id, version, day in (
            (held["id"], dips["id"], after), (other["id"], dips["id"], START),
            (held["id"], tuned["id"], START),
        ):  # fmt: skip
            assert "needs a mandate" in refused(
                own, OF_A_STRATEGY, account_id, version, "two", day, day, "open"
            )
        own.execute("UPDATE practice_mandates SET is_ended = true WHERE id = %s", (row["id"],))
        assert "needs a mandate" in refused(
            own, OF_A_STRATEGY, held["id"], dips["id"], "two", START, START, "open"
        )
        assert "new yes" in refused(own, "UPDATE practice_mandates SET is_ended = false")
        refused(own, "UPDATE practice_mandates SET most_order_value = 1e9",
                error=psycopg.errors.InsufficientPrivilege)  # fmt: skip


def test_an_order_only_changes_its_state_and_only_forward(conn) -> None:
    held = account(conn)
    placed = order(conn, held)
    refused(conn, ORDER, held["id"], "o", START, END, "open", error=psycopg.errors.UniqueViolation)
    refused(conn, ORDER, held["id"], "new", START, END, "filled")
    # An Indian account trades no American shares.
    refused(conn, ORDER.replace("'IN'", "'US'"), held["id"], "new", START, END, "open",
            error=psycopg.errors.ForeignKeyViolation)  # fmt: skip
    refused(conn, "UPDATE practice_orders SET quantity = 99",
            error=psycopg.errors.InsufficientPrivilege)  # fmt: skip
    move = "UPDATE practice_orders SET state = %s, reason = %s WHERE id = %s"
    conn.execute(move, ("partly", "thin", placed["id"]))
    assert "partly" in refused(conn, move, "open", "", placed["id"])
    conn.execute(move, ("lapsed", "the day is over", placed["id"]))
    for state in ("open", "partly", "filled", "cancelled"):
        assert "stays so" in refused(conn, move, state, "", placed["id"])


def test_an_order_never_gets_more_than_it_asked_for(conn) -> None:
    placed = order(conn, account(conn))
    conn.execute(FILL, (placed["id"], START, 6))
    refused(conn, FILL, placed["id"], START, 1, error=psycopg.errors.UniqueViolation)
    assert "more than" in refused(conn, FILL, placed["id"], START + timedelta(1), 5)
    assert "outside its days" in refused(conn, FILL, placed["id"], START + timedelta(9), 1)
    assert "outside its days" in refused(conn, FILL, placed["id"], START - timedelta(1), 1)
    conn.execute(FILL, (placed["id"], START + timedelta(1), 4))
    stopped = order(conn, account(conn, "b"), "p", "refused")
    assert "cannot be filled" in refused(conn, FILL, stopped["id"], START, 1)


def test_money_that_was_booked_stays_booked(conn) -> None:
    held = account(conn)
    conn.execute(CASH, (held["id"], START, "opening", 500000, START, "k"))
    refused(conn, CASH, held["id"], START, "opening", 500000, START, "k",
            error=psycopg.errors.UniqueViolation)  # fmt: skip
    wrong = [("buy", 100), ("charge", 5), ("taken", 1), ("sell", -100), ("dividend", -1),
             ("added", D("Infinity")), ("sell", D("NaN"))]  # fmt: skip
    for kind, amount in wrong:
        refused(conn, CASH, held["id"], START, kind, amount, START, f"{kind}{amount}",
                error=psycopg.errors.CheckViolation)  # fmt: skip
    for amount in (-250, 250):  # A future gains or loses every evening.
        conn.execute(CASH, (held["id"], START, "settled", amount, START, f"settled{amount}"))
    refused(conn, CASH, held["id"], START, "sell", 1, START - timedelta(1), "early",
            error=psycopg.errors.CheckViolation)  # fmt: skip
    for table in ("practice_cash", "practice_fills"):
        refused(conn, f"DELETE FROM {table}", error=psycopg.errors.InsufficientPrivilege)


def test_not_even_the_owner_of_the_database_rewrites_the_books(db, founder, owner) -> None:
    with db.space(founder.tenant_id) as own:
        dips = store.save_version(own, "Dips", rules(), "you")
        store.holdout(own, dips["strategy_id"], DAYS)
        fill_all(own, dips)
    for table, change in {
        "practice_cash": "amount = 1", "practice_fills": "quantity = 1",
        "practice_days": "cash = 1", "practice_actions": "value = 3", "quant_tries": "family = 'x'",
        "quant_holdouts": "end_day = '2030-01-01'", "strategy_versions": "note = 'x'",
    }.items():  # fmt: skip
        for query in (f"UPDATE {table} SET {change}", f"DELETE FROM {table}"):
            with pytest.raises(psycopg.Error, match="never changed or removed"):
                owner.execute(query)
    # Only a user who leaves takes everything along.
    owner.execute("DELETE FROM auth.tenants WHERE id = %s", (founder.tenant_id,))
    for table in TABLES:
        assert owner.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0, table


# Rights


def reading(*rights: tuple[str, Rights]) -> SimpleNamespace:
    made = [SourceRef(provider=name, dataset="prices", retrieved_at=datetime.now(UTC),
                      licence_id="own" if name == "yours" else name, rights=held)
            for name, held in rights]  # fmt: skip
    return SimpleNamespace(sources=dict(enumerate(made)))


def test_a_source_that_bars_a_use_is_named() -> None:
    every = Rights(derive=True, paper_trading=True)
    ctx = reading(("yahoo", every), ("amfi", Rights(store=True)), ("yours", OWN))
    for use, what in (("derive", "test rules"), ("paper_trading", "practice trades")):
        with pytest.raises(CannotDo, match=what) as caught:
            store.allowed(ctx, use)
        assert "AMFI" in caught.value.reason and "Yahoo" not in caught.value.reason
        assert (caught.value.reason_code, caught.value.status) == (
            f"right_missing:{use}", "not_entitled"
        )  # fmt: skip
    # What you typed yourself needs nobody's leave.
    store.allowed(reading(("yahoo", every), ("yours", OWN)), "paper_trading")


def test_a_check_without_anything_to_check_is_no_yes() -> None:
    rule_book = SimpleNamespace(sources={1: rulebook.value("stt.delivery.buy").source})
    for ctx in (reading(), reading(("yours", OWN)), rule_book):
        with pytest.raises(RuntimeError):
            store.allowed(ctx, "derive")
    with pytest.raises(ValueError):
        store.allowed(reading(("yahoo", Rights(ai_process=True))), "ai_process")
