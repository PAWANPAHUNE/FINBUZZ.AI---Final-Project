"""The journal of trade ideas. UD-19 to UD-22 are defects of the original that must not return."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import psycopg
import pytest

from finbuzz.core.config import Settings
from finbuzz.finance import trades
from finbuzz.services.theses import store
from finbuzz.services.theses.store import Deal, Idea, NotPossible
from finbuzz.services.theses.views import summary

from .conftest import member
from .fake_data import FakeData, weekdays
from .service_help import run_capability

TODAY = date(2026, 3, 2)
D = Decimal


def idea(**more) -> Idea:
    return Idea(**{"symbol": "infy", "statement": "Base breakout", "kind": "breakout", **more})


def deal(quantity, price, day=date(2026, 1, 5), charges=0, **more) -> Deal:
    return Deal(quantity=quantity, price=price, day=day, charges=charges, **more)


@pytest.fixture
def conn(db, founder):
    with db.space(founder.tenant_id) as made:
        yield made


def key() -> str:
    return uuid4().hex


def opened(conn, quantity=100, price=100, charges=0, **more) -> dict:
    row = store.create(conn, idea(**more), key(), date(2026, 1, 1))
    return store.open_position(
        conn, row["id"], key(), deal(quantity, price, charges=charges), TODAY
    )


def test_a_trade_goes_from_idea_to_closed_and_keeps_its_history(conn) -> None:
    row = store.create(conn, idea(planned_entry=100, stop=95, target=120), key(), date(2026, 1, 1))
    assert row["status"] == "idea" and row["symbol"] == "INFY"
    assert row["next_review"] == date(2026, 1, 31)
    assert store.ready(conn, row["id"], key(), date(2026, 1, 2))["status"] == "entry_ready"
    row = store.open_position(conn, row["id"], key(), deal(100, 100, charges=20), TODAY)
    assert row["status"] == "active" and row["risk_at_open"] == 500

    # 40 at 110: 400 - 8 of the entry charges - 5 = 387.
    row = store.reduce(conn, row["id"], key(), deal(40, 110, date(2026, 1, 20), 5), TODAY)
    assert row["status"] == "partly_closed" and row["quantity"] == 60 and row["realised"] == 387
    # 60 at 95: -300 - 12 - 5 = -317.
    row = store.reduce(conn, row["id"], key(), deal(60, 95, date(2026, 2, 2), 5), TODAY)
    assert row["status"] == "closed" and row["realised"] == 70 and row["next_review"] is None

    kinds = [e["kind"] for e in store.history(conn, row["id"])]
    assert kinds == ["made", "ready", "opened", "reduced", "closed"]
    rows = store.results(conn, "IN", date(2026, 1, 1), TODAY)
    assert [r["realised"] for r in rows] == [387, -317]


def test_buying_more_averages_the_entry_and_a_short_sale_gains_when_it_falls(conn) -> None:
    row = opened(conn, 100, 100, charges=10)
    row = store.add(conn, row["id"], key(), deal(50, 130, date(2026, 1, 6), 5), TODAY)
    assert row["average_entry"] == 110 and row["entry_charges_left"] == 15

    future = store.create(
        conn, idea(symbol="NIFTY50", short=True, point_value=75, stop=24100), key(), TODAY
    )
    store.open_position(conn, future["id"], key(), deal(2, 24000), TODAY)
    row = store.reduce(conn, future["id"], key(), deal(2, 23900, date(2026, 1, 6)), TODAY)
    assert row["realised"] == 100 * 75 * 2


def test_ud_19_the_same_idea_is_kept_once_and_a_similar_one_never_overwrites_it(conn) -> None:
    first = store.create(conn, idea(), key(), TODAY)
    again = store.create(conn, idea(), key(), TODAY)
    other = store.create(conn, idea(statement="Another reason, same day"), key(), TODAY)

    assert again["existed"] and again["id"] == first["id"]
    assert not other["existed"] and other["id"] != first["id"]
    assert store.get(conn, first["id"])["statement"] == "Base breakout"


def test_a_weekly_screen_finds_an_idea_that_waits_but_not_one_with_new_prices(conn) -> None:
    def week(entry, **more):
        return idea(source="a screen", planned_entry=entry, stop=None, target=None, **more)

    first = store.create(conn, week(100), key(), TODAY)
    # Another day and other words, with a price within a tenth: the same idea.
    assert store.waiting_like(conn, week(109, statement="Still so"))["id"] == first["id"]
    # After a 1:1 bonus, with a stop, from another screen or typed by hand it is a new one.
    for other in (
        week(50),
        idea(source="a screen", planned_entry=100, stop=90, target=None),
        week(100, kind="breakout two"),
        idea(planned_entry=100, stop=None, target=None),
    ):
        assert store.waiting_like(conn, other) is None
    store.open_position(conn, first["id"], key(), deal(10, 100), TODAY)
    assert store.waiting_like(conn, week(100)) is None, "it is bought and waits no more"


def test_the_same_key_twice_changes_nothing(conn) -> None:
    row = opened(conn)
    same = key()
    for _ in range(2):
        row = store.reduce(conn, row["id"], same, deal(40, 110, date(2026, 1, 6)), TODAY)
    assert row["quantity"] == 60 and row["realised"] == 400


@pytest.mark.parametrize(
    ("change", "says"),
    [
        (lambda c, i: store.reduce(c, i, key(), deal(101, 110, TODAY), TODAY), "cannot sell more"),
        (lambda c, i: store.reduce(c, i, key(), deal(1, 9, date(2026, 1, 4)), TODAY), "order"),
        (lambda c, i: store.reduce(c, i, key(), deal(1, 9, date(2026, 3, 3)), TODAY), "future"),
        (lambda c, i: store.reduce(c, i, key(), deal("1.5", 9, TODAY), TODAY), "whole"),
        (lambda c, i: store.ready(c, i, key(), TODAY), "only a new idea"),
        (lambda c, i: store.invalidate(c, i, key(), TODAY, "no"), "still hold"),
        (lambda c, i: store.write(c, i, key(), TODAY, "lessons", "x"), "when the trade is over"),
    ],
)
def test_a_change_that_does_not_fit_is_refused(conn, change, says) -> None:
    row = opened(conn)
    with pytest.raises(NotPossible, match=says):
        change(conn, row["id"])
    assert store.get(conn, row["id"])["quantity"] == 100


def test_a_stop_on_the_wrong_side_is_refused_until_the_gap_is_acknowledged(conn) -> None:
    with pytest.raises(NotPossible, match="below the entry"):
        store.create(conn, idea(planned_entry=100, stop=105), key(), TODAY)
    row = store.create(conn, idea(planned_entry=100, stop=95), key(), date(2026, 1, 1))
    with pytest.raises(NotPossible, match="below the entry"):
        store.open_position(conn, row["id"], key(), deal(10, 88), TODAY)

    row = store.open_position(conn, row["id"], key(), deal(10, 88), TODAY, past_stop=True)

    assert row["risk_at_open"] is None
    assert D(store.history(conn, row["id"])[-1]["details"]["filled_past_the_stop"]) == 95


def test_an_exact_time_is_the_time_at_the_exchange(conn) -> None:
    row = store.create(conn, idea(symbol="AAPL", market="US"), key(), date(2026, 1, 1))
    late = datetime(2026, 1, 5, 15, 30)
    store.open_position(conn, row["id"], key(), deal(1, 100, at=late), TODAY)
    saved = store.history(conn, row["id"])[-1]["at"]
    assert saved == datetime(2026, 1, 5, 20, 30, tzinfo=UTC)
    # 10:00 in New York on the 6th is given with a day of the 5th.
    wrong = datetime(2026, 1, 6, 15, 0, tzinfo=UTC)
    with pytest.raises(NotPossible, match="not on the day"):
        store.reduce(conn, row["id"], key(), deal(1, 90, at=wrong), TODAY)


def test_a_stop_above_the_entry_may_protect_a_profit_and_the_old_one_stays(conn) -> None:
    row = opened(conn, stop=95)
    row = store.change_plan(conn, row["id"], key(), TODAY, stop=D(105))
    assert row["stop"] == 105
    assert D(store.history(conn, row["id"])[-1]["details"]["before"]["stop"]) == 95


def test_a_split_keeps_the_value_and_the_result(conn) -> None:
    row = opened(conn, 100, 100, stop=90)
    row = store.split(conn, row["id"], key(), date(2026, 1, 10), D(2), TODAY)
    assert (row["quantity"], row["average_entry"], row["stop"]) == (200, 50, 45)
    row = store.reduce(conn, row["id"], key(), deal(200, 55, date(2026, 1, 12)), TODAY)
    assert row["realised"] == 1000


def test_reviews_move_on_and_what_is_due_is_found(conn) -> None:
    row = store.create(conn, idea(review_every=7), key(), date(2026, 1, 1))
    assert [r["id"] for r in store.due(conn, date(2026, 1, 8))] == [row["id"]]
    row = store.review(conn, row["id"], key(), date(2026, 1, 8), "warn", "weak volume")
    assert row["next_review"] == date(2026, 1, 15) and row["review_state"] == "warn"
    assert store.due(conn, date(2026, 1, 8)) == []


def test_ud_22_a_win_needs_a_profit_after_charges() -> None:
    def row(realised):
        return {"realised": realised, "risk_at_open": 100, "status": "closed"}

    made = summary([row(300), row(0), row(-100), row(-50)])
    assert made["wins"] == 1 and made["win_rate"] == 25 and made["losses"] == 2
    assert made["average_loss"] == -75 and made["profit_factor"] == 2 and made["expectancy"] == 37.5
    assert made["times_risk"] == 0.38


def test_ud_22_an_idea_proven_wrong_is_not_in_the_win_rate(db, founder) -> None:
    with db.space(founder.tenant_id) as conn:
        good, bad = opened(conn), opened(conn, statement="Second")
        store.reduce(conn, good["id"], key(), deal(100, 110, date(2026, 1, 6)), TODAY)
        store.reduce(conn, bad["id"], key(), deal(100, 90, date(2026, 1, 6)), TODAY, invalid=True)

    shown = run_capability(db, founder, "journal.results", {"end": "2026-03-01"})["result"]

    assert shown["payload"]["data"]["total"]["trades"] == 1
    assert shown["payload"]["data"]["proven_wrong"] == 1
    # The loss is real money: +1,000 and -1,000.
    assert shown["payload"]["data"]["total"]["result"] == 1000
    assert shown["payload"]["data"]["result_of_all"] == 0


def test_each_sale_counts_once_in_the_time_in_which_it_was_made(db, founder) -> None:
    """100 at 100: 50 sold at 120 in January (+1,000), 50 at 90 in February (-500)."""
    with db.space(founder.tenant_id) as conn:
        row, other = opened(conn), opened(conn, statement="Second")
        store.reduce(conn, row["id"], key(), deal(50, 120, date(2026, 1, 20)), TODAY)
        store.reduce(conn, row["id"], key(), deal(50, 90, date(2026, 2, 10)), TODAY)
        store.reduce(conn, other["id"], key(), deal(100, 101, date(2026, 1, 21)), TODAY)

    def of(start: str, end: str) -> dict:
        given = {"start": start, "end": end}
        run = run_capability(db, founder, "journal.results", given)["result"]["payload"]
        return run["data"] | {"notes": " ".join(run["notes"])}

    january, february = of("2026-01-01", "2026-01-31"), of("2026-02-01", "2026-02-28")
    assert january["result_of_all"] == 1100 and january["result_of_part_sales"] == 1000
    assert february["result_of_all"] == -500 and february["total"]["result"] == 500
    assert "1,000" in february["notes"] and "before this time" in february["notes"]
    assert of("2026-01-01", "2026-02-28")["result_of_all"] == 600


def test_the_answer_says_when_one_trade_carries_the_result(db, founder) -> None:
    """+3,000 and +200 and -100: without the first there is almost nothing."""
    with db.space(founder.tenant_id) as conn:
        for price, words in ((130, "First"), (102, "Second"), (99, "Third")):
            row = opened(conn, statement=words)
            store.reduce(conn, row["id"], key(), deal(100, price, date(2026, 1, 6)), TODAY)
    said = run_capability(db, founder, "journal.results", {"end": "2026-03-01"})["result"]
    carries = said["payload"]["data"]["one_trade_carries"]
    assert (carries["gave"], carries["without"]) == (3000, 100)
    assert "One trade carries this result" in said["payload"]["notes"][0]


def test_no_trade_carries_a_result_that_many_made(db, founder) -> None:
    with db.space(founder.tenant_id) as conn:
        for words in ("First", "Second"):  # Two even ones: neither carries the other.
            row = opened(conn, statement=words)
            store.reduce(conn, row["id"], key(), deal(100, 110, date(2026, 1, 6)), TODAY)
    said = run_capability(db, founder, "journal.results", {"end": "2026-03-01"})["result"]
    assert said["payload"]["data"]["one_trade_carries"] is None


# The worst and best price while held


def held(db, founder, fake, **more) -> dict:
    with db.space(founder.tenant_id) as conn:
        row = opened(conn, symbol="UPCO", **more)
        store.reduce(conn, row["id"], key(), deal(100, 104, date(2026, 1, 8)), TODAY)
    return run_capability(db, founder, "journal.look_back", {"idea": str(row["id"])}, data=fake)


def prices(closes) -> FakeData:
    fake = FakeData(today=TODAY)
    fake.share("UPCO", start=date(2026, 1, 5), closes=closes, wiggle=2)
    return fake


def test_ud_21_worst_and_best_use_high_and_low_and_turn_round_for_a_short_sale(db, founder) -> None:
    # Closes 100, 110, 96, 104; each high 1% above and each low 1% below the day's open or close.
    shown = held(db, founder, prices([100, 110, 96, 104]))["result"]["payload"]["data"]["idea"]
    assert shown["mfe_percent"] == pytest.approx(11.1) and shown["mae_percent"] == pytest.approx(
        -4.96
    )
    assert shown["measured"]["source"] == "synthetic"

    far = trades.reach(100, date(2026, 1, 5), prices([100, 110, 96, 104]).bars(
        "UPCO", date(2026, 1, 5)).rows, short=True)  # fmt: skip
    assert far.worst == pytest.approx(-11.1) and far.best == pytest.approx(4.96)


def test_ud_21_a_split_while_held_does_not_look_like_a_crash(db, founder) -> None:
    fake = prices([100, 110, 96, 104, 104])
    fake.split("UPCO", date(2026, 1, 7), 2)
    with db.space(founder.tenant_id) as conn:
        row = opened(conn, symbol="UPCO")
        given = {"idea": str(row["id"])}
    # Not recorded in the journal yet: said, and nothing is measured.
    run = run_capability(db, founder, "journal.look_back", given, data=fake)
    assert run["result"]["status"] == "partial"
    assert run["result"]["reason_code"] == "split_not_recorded"

    with db.space(founder.tenant_id) as conn:
        store.split(conn, row["id"], key(), date(2026, 1, 7), D(2), TODAY)
    run = run_capability(db, founder, "journal.look_back", given, data=fake)
    assert run["result"]["payload"]["data"]["idea"]["mae_percent"] == pytest.approx(-4.96)


def test_ud_20_missing_prices_never_erase_what_was_measured(db, founder) -> None:
    first = held(db, founder, prices([100, 110, 96, 104]))
    row = first["result"]["payload"]["data"]["idea"]

    run = run_capability(
        db, founder, "journal.look_back", {"idea": row["id"]}, data=FakeData(today=TODAY)
    )

    assert run["result"]["status"] == "partial"
    assert run["result"]["payload"]["data"]["idea"]["mfe_percent"] == row["mfe_percent"]


# Through the capabilities


def test_the_whole_way_through_the_service(db, founder) -> None:
    def do(name, **given):
        run = run_capability(db, founder, f"journal.{name}", given, data=FakeData())
        assert run["result"]["payload"], run["reason"]
        return run["result"]["payload"]["data"]

    row = do("new_idea", symbol="INFY", statement="Base", planned_entry=1500, stop=1425)
    one = {"idea": row["id"]}
    do("ready", **one)
    today = weekdays(date.today() - timedelta(4), 1)[0].isoformat()
    do("entry", **one, deal={"quantity": 66, "price": 1500, "day": today, "charges": 66})
    do("change_plan", **one, stop=1450)
    done = do("exit", **one, reason="target", deal={"quantity": 66, "price": 1600, "day": today})
    assert done["status"] == "closed" and done["realised"] == 6534
    do("write", **one, text="Sold too early", kind="lessons")
    assert do("idea", **one)["idea"]["lessons"] == "Sold too early"
    assert len(do("ideas", show="over")["ideas"]) == 1


def test_a_refusal_is_said_in_plain_words(db, founder) -> None:
    run = run_capability(db, founder, "journal.ready", {"idea": str(uuid4())})
    assert run["result"]["payload"] is None
    assert run["reason"] == "there is no such idea in your journal"


def test_another_user_cannot_see_or_change_an_idea(
    db, founder, settings: Settings, owner: psycopg.Connection
) -> None:
    with db.space(founder.tenant_id) as conn:
        row = opened(conn)
    ravi = member(settings, owner, "ravi@example.com")

    run = run_capability(db, ravi, "journal.idea", {"idea": str(row["id"])})
    assert run["result"]["payload"] is None and "INFY" not in str(run["result"])
    with db.space(ravi.tenant_id) as conn:
        assert store.listing(conn) == []
        with pytest.raises(NotPossible):
            store.invalidate(conn, UUID(str(row["id"])), key(), TODAY, "x")


def test_history_cannot_be_rewritten(db, founder) -> None:
    with db.space(founder.tenant_id) as conn:
        opened(conn)
    for text in ("UPDATE thesis_events SET note = 'x'", "DELETE FROM thesis_events"):
        with pytest.raises(psycopg.errors.InsufficientPrivilege), db.space(founder.tenant_id) as c:
            c.execute(text)


# Matching fills


def fill(day, side, quantity, price, charges=0, symbol="A") -> trades.Fill:
    return trades.Fill(date(2026, 1, day), symbol, side, D(quantity), D(price), D(charges))


def test_fills_are_matched_first_in_first_out_with_their_share_of_the_charges() -> None:
    done, left = trades.match(
        [fill(1, "buy", 100, 10, 10), fill(2, "buy", 100, 12, 10), fill(3, "sell", 150, 15, 30)]
    )
    assert [(t.quantity, t.gross, t.charges) for t in done] == [(100, 500, 30), (50, 150, 15)]
    assert done[0].net == 470
    assert [(lot.left, lot.fill.price) for lot in left] == [(50, 12)]


def test_selling_more_than_held_opens_a_short_sale() -> None:
    done, left = trades.match([fill(1, "sell", 10, 100), fill(2, "buy", 15, 90)])
    assert done[0].short and done[0].gross == 100
    assert left[0].fill.side == "buy" and left[0].left == 5


# Correcting a typing mistake


def entry_of(conn, row, kind) -> int:
    return next(e["id"] for e in store.history(conn, row["id"]) if e["kind"] == kind)


def test_a_correction_works_the_trade_out_again_and_keeps_the_wrong_row(conn) -> None:
    row = opened(conn, 100, 1000, charges=10, stop=950)  # one zero too many
    store.reduce(conn, row["id"], key(), deal(40, 110, date(2026, 1, 6), 4), TODAY)
    store.reduce(conn, row["id"], key(), deal(60, 90, date(2026, 1, 7), 6), TODAY)

    right = store.Correction(price=100)
    row = store.correct(conn, row["id"], key(), entry_of(conn, row, "opened"), right, "Typo", TODAY)

    # 40 x 10 - 4 - 4 = 392; 60 x -10 - 6 - 6 = -612.
    assert row["realised"] == -220 and row["status"] == "closed"
    assert [e["realised"] for e in store.history(conn, row["id"])[2:]] == [392, -612]
    assert [r["realised"] for r in store.results(conn, "IN", date(2026, 1, 1), TODAY)] == [
        392, -612,
    ]  # fmt: skip
    every = store.full_history(conn, row["id"])
    wrong = next(e for e in every if e["kind"] == "opened" and e["replaced_by"])
    assert wrong["price"] == 1000 and wrong["replaced_by"] == entry_of(conn, row, "opened")
    assert row["risk_at_open"] is None  # the stop of 950 is above the right price


def test_a_corrected_trade_equals_one_typed_right_the_first_time(conn) -> None:
    def whole_trade(first, statement) -> dict:
        row = opened(conn, 100, first, charges=7, statement=statement, stop=80)
        store.add(conn, row["id"], key(), deal(50, 130, date(2026, 1, 6), 5), TODAY)
        store.split(conn, row["id"], key(), date(2026, 1, 8), D(2), TODAY)
        return store.reduce(conn, row["id"], key(), deal(120, 60, date(2026, 1, 9), 3), TODAY)

    good, bad = whole_trade(100, "Good"), whole_trade(90, "Bad")
    entry = entry_of(conn, bad, "opened")
    done = store.correct(conn, bad["id"], key(), entry, store.Correction(price=100), "x", TODAY)
    same = set(store.REPLAYED) | {"stop"}
    assert {n: done[n] for n in same} == {n: good[n] for n in same}


def test_a_sale_that_never_happened_opens_the_trade_again(conn) -> None:
    row = opened(conn)
    row = store.reduce(conn, row["id"], key(), deal(100, 90, date(2026, 1, 6)), TODAY)
    gone = store.Correction(never_happened=True)
    entry, same = entry_of(conn, row, "closed"), key()
    for _ in range(2):  # a repeated run changes nothing
        row = store.correct(conn, row["id"], same, entry, gone, "Typed twice", TODAY)
    assert row["status"] == "active" and row["quantity"] == 100 and row["realised"] == 0
    assert row["closed_on"] is None and row["next_review"] == date(2026, 4, 1)
    assert store.results(conn, "IN", date(2026, 1, 1), TODAY) == []
    row = store.reduce(conn, row["id"], key(), deal(100, 95, date(2026, 1, 5)), TODAY)
    assert row["realised"] == -500


@pytest.mark.parametrize(
    ("kind", "right", "says"),
    [
        ("opened", {"quantity": 30}, "cannot sell more"),
        ("opened", {"never_happened": True}, "first purchase is needed"),
        ("opened", {"day": "2026-01-09"}, "in their order"),
        ("reduced", {"day": "2026-03-09"}, "future"),
        ("reduced", {}, "at least one"),
        ("reduced", {"quantity": 100}, "nothing would be left"),
        ("made", {"price": 1}, "no purchase or sale"),
    ],
)
def test_a_correction_that_does_not_fit_is_refused(conn, kind, right, says) -> None:
    row = opened(conn)
    store.reduce(conn, row["id"], key(), deal(40, 110, date(2026, 1, 6)), TODAY)
    store.reduce(conn, row["id"], key(), deal(10, 110, date(2026, 1, 7)), TODAY)
    with pytest.raises(NotPossible, match=says):
        entry = entry_of(conn, row, kind)
        store.correct(conn, row["id"], key(), entry, store.Correction(**right), "x", TODAY)


def test_both_rows_of_a_correction_are_shown(db, founder) -> None:
    with db.space(founder.tenant_id) as conn:
        row = opened(conn, 100, 1000)
        entry = entry_of(conn, row, "opened")
    given = {"idea": str(row["id"]), "entry": entry, "right": {"price": 100}, "reason": "Zero"}
    run = run_capability(db, founder, "journal.correct", given)
    assert run["result"]["payload"]["data"]["average_entry"] == 100
    table = run_capability(db, founder, "journal.idea", {"idea": str(row["id"])})
    rows = table["result"]["payload"]["tables"][0]["rows"]
    assert [r[3] for r in rows] == ["", 1000, 100] and rows[1][8] == rows[2][7]


def test_a_part_sale_of_an_open_trade_is_in_the_money_of_all_trades(db, founder) -> None:
    with db.space(founder.tenant_id) as conn:
        good, half = opened(conn), opened(conn, statement="Second")
        store.reduce(conn, good["id"], key(), deal(100, 110, date(2026, 1, 6)), TODAY)
        store.reduce(conn, half["id"], key(), deal(50, 20, date(2026, 1, 6)), TODAY)
    run = run_capability(db, founder, "journal.results", {"end": "2026-03-01"})
    data = run["result"]["payload"]["data"]
    assert data["result_of_part_sales"] == -4000 and data["result_of_all"] == -3000


def test_yahoos_endings_name_the_same_share() -> None:
    assert idea(symbol="infy.ns").symbol == idea(symbol="INFY.BO").symbol == "INFY"
    assert idea(symbol="BRK.B").symbol == "BRK.B"
