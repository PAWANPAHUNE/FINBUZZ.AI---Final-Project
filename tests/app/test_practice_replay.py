"""Practice on days that have been, through the same doors as a person. All prices are made up."""

from __future__ import annotations

import csv
import io
import json
import re
import threading
from datetime import date, time, timedelta
from decimal import Decimal as D

import pytest

from finbuzz.data.contracts import Bar
from finbuzz.files import store
from finbuzz.quant import spec
from finbuzz.quant.practice import day as days_
from finbuzz.services.practice import catch_up
from finbuzz.services.registry import get
from finbuzz.web import fresh

from .fake_data import FakeData, weekdays
from .practice_help import allow, set_clock
from .quant_help import rules_of, set_rates, walk
from .service_help import decide, go_on, run_capability

DAYS = weekdays(date(2021, 10, 1), 520)
FIRST = 300
"""The replays begin on DAYS[300], two months before the first settlement rule of the rule book.
The last day, the present of these tests, lies after it."""
NAMES = {"ANTILIA": 500.0, "BEEHIVE": 1000.0, "CATALYST": 200.0, "DOGWOOD": 80.0, "EELGRASS": 50.0}
ID = re.compile(r"\b[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}\b|\b(?=\w*\d)[0-9a-f]{8}\b")

NOW = re.compile(r"20(?:2[6-9]|[3-9]\d)-\d\d-\d\d[T ][\d:.]+(?:\+\d\d:\d\d|Z)?|\"id\": \d+")
"""When a line was saved is a time of the present, and its number counts all accounts."""


def market(rows: dict | None = None, index: tuple = tuple(NAMES)) -> FakeData:
    """Paths by chance, a day like any other. The last day is long before the real one."""
    fake = FakeData(today=DAYS[-1])
    held = rows or {s: walk(n, len(DAYS), p, move=0.8, gap=0.2)
                    for n, (s, p) in enumerate(NAMES.items())}  # fmt: skip
    for symbol, made in held.items():
        fake.bars_of(symbol, bars(made))
    fake.bars_of("NIFTY50", bars(walk(99, len(DAYS), 10_000, move=0.5, gap=0.1)))
    fake._instruments["IN", "NIFTY50"] = fake.instrument("NIFTY50").model_copy(
        update={"kind": "index"})  # fmt: skip
    fake.index("NIFTY50", list(index), since=DAYS[0])
    set_rates(fake)
    fake.set_rule("tick.equity", [[None, 0.05]])
    return fake


def bars(rows: list) -> list[Bar]:
    return [Bar(day=DAYS[n], open=r[0], high=r[1], low=r[2], close=r[3],
                volume=r[4] if len(r) > 4 else 1e6) for n, r in enumerate(rows) if r]  # fmt: skip


def flat(price: float, days: int = len(DAYS), volume: float = 1e6) -> list:
    return [(price, price * 1.005, price * 0.995, price, volume)] * days


class Player:
    """A person who practises on days that have been."""

    def __init__(self, db, user, settings, monkeypatch, data: FakeData | None = None) -> None:
        self.db, self.user, self.settings = db, user, settings
        self.data = data or market()
        set_clock(monkeypatch, DAYS[-1], time(21))
        allow(settings, user.tenant_id)

    def try_(self, name: str, /, **given) -> dict:
        return run_capability(self.db, self.user, name, given, data=self.data)

    def do(self, name: str, /, **given) -> dict:
        return self.told(self.try_(name, **given))

    def told(self, run: dict) -> dict:
        assert run["result"] and run["result"]["payload"], (run["status"], run["reason"])
        return run["result"]["payload"] | {"status": run["result"]["status"]}

    def open(self, first: int = FIRST, **more) -> dict:
        return self.do("practice.open", **{"name": "Then", "cash": 500_000,
                                           "from_day": DAYS[first], **more})  # fmt: skip

    def buy(self, symbol: str = "ANTILIA", quantity: int = 10, **more) -> dict:
        given = {
            "symbol": symbol,
            "side": "buy",
            "quantity": quantity,
            "why": "It looked strong",
            **more,
        }
        given.setdefault("give_up", self.price(symbol) * 9 // 10 if symbol in NAMES else 1)
        return self.try_("practice.order", **given)

    def price(self, symbol: str) -> int:
        return int(self.data.bars(symbol, DAYS[FIRST - 5], DAYS[FIRST]).last.close)

    def yes(self, run: dict, answer: bool = True) -> dict:
        decide(self.settings, self.db, self.user, run, answer)
        return self.go_on(run)

    def go_on(self, run: dict) -> dict:
        return go_on(self.db, self.user, run["id"], data=self.data)

    def rows(self, query: str, *asked) -> list[dict]:
        with self.db.space(self.user.tenant_id) as conn:
            return conn.execute(query, asked).fetchall()


@pytest.fixture
def player(db, founder, settings, monkeypatch) -> Player:
    return Player(db, founder, settings, monkeypatch)


def fact(made: dict, label: str):
    [found] = [f["value"] for f in made["facts"] if f["label"] == label]
    return found


def table(made: dict, title: str) -> list[list]:
    return next((t["rows"] for t in made["tables"] if t["title"] == title), [])


# Point 3: nothing knows what came later


def planted() -> FakeData:
    """The same past as `market()`. From the fourth day of the replay on all goes another way."""
    fake, later = market(), FIRST + 3
    for symbol in (*NAMES, "NIFTY50"):
        fake._rows["IN", symbol] = [
            r if r.day < DAYS[later] else r.model_copy(update={
                "open": r.open * 3, "high": r.high * 3, "low": r.low * 3, "close": r.close * 3})
            for r in fake._rows["IN", symbol]
        ]  # fmt: skip
    fake.split("BEEHIVE", DAYS[FIRST + 12], 5)
    fake.dividend("ANTILIA", DAYS[later], 9)
    fake._members["NIFTY50"] = [
        *((s, DAYS[0], DAYS[later - 1]) for s in NAMES),
        ("NEWCOMER", DAYS[later], None),
    ]
    fake.bars_of("NEWCOMER", bars([None] * later + flat(70, len(DAYS) - later)))
    gone = fake._instruments["IN", "CATALYST"]
    fake._instruments["IN", "CATALYST"] = gone.model_copy(update={"delisted_on": DAYS[later + 5]})
    return fake


YEARS = re.compile(r"(?<![\w.+-])202[123](?![\w.]|:)")
"""The years of the made-up prices, but not such digits within a price or the number of a row."""

GIVE_UP = {s: int(market().bars(s, DAYS[FIRST - 5], DAYS[FIRST]).last.close * 0.9)
           for s in ("ANTILIA", "BEEHIVE", "CATALYST")}  # fmt: skip
"""Of the world without a later split: a person reads it on the page."""


def played(player: Player, data: FakeData, name: str, evenings: int) -> list[str]:
    """Everything that a person is told on the way, without the numbers of the records."""
    player.data, said = data, [player.open(name=name)]
    for symbol in ("ANTILIA", "BEEHIVE"):
        said.append(player.told(player.buy(symbol, account=name, give_up=GIVE_UP[symbol])))
    said.append(player.do("practice.ticket", symbol="CATALYST", side="buy", quantity=5,
                          condition="close > sma(close, 50) * 1.5", account=name))  # fmt: skip
    unknown = player.buy("NEWCOMER", give_up=60, account=name)
    said.append({"reason": unknown["reason"]})
    for n in range(evenings + 1):
        said += [player.do("practice.next_day", account=name)] if n else []
        said += [player.do("practice.look", account=name),
                 player.do("practice.look", account=name, symbol="BEEHIVE"),
                 player.do("practice.account", account=name),
                 player.do("practice.review", account=name)]  # fmt: skip
    said.append(player.told(player.buy("CATALYST", account=name, give_up=GIVE_UP["CATALYST"])))
    return [ID.sub("id", NOW.sub("", json.dumps(one, sort_keys=True, default=str)))
            .replace(name, "Then") for one in said]  # fmt: skip


def test_no_answer_on_the_way_changes_with_what_came_later(player) -> None:
    """Prices, a split, a dividend, the members of the index, a new share and the end of an old one
    are planted after the third day. Up to that evening nobody can tell the two worlds apart."""
    one, other = played(player, market(), "Uno", 2), played(player, planted(), "Due", 2)
    assert len(one) == len(other)
    for n, (a, b) in enumerate(zip(one, other, strict=True)):
        assert a == b, f"answer {n} knew what came later"
    # And one day later they can.
    ends = []
    for name, data in (("Uno", market()), ("Due", planted())):
        player.data = data
        ends.append(fact(player.do("practice.next_day", account=name), "Money and shares"))
    assert ends[0] != ends[1]


def test_what_a_run_keeps_knows_nothing_of_later_either(player) -> None:
    """The steps of a run can be read on its page."""
    player.data = planted()
    player.open()
    player.buy("BEEHIVE")
    player.do("practice.next_day")
    player.do("practice.look", symbol="BEEHIVE")
    text = json.dumps(player.rows("SELECT response, result FROM run_steps JOIN runs "
                                  "ON runs.id = run_steps.run_id"), default=str)  # fmt: skip
    text = re.sub(r'"(retrieved_at|as_of)": "[^"]*"', "", text)
    seen = {d for d in re.findall(r"20\d\d-\d\d-\d\d", text) if d < "2026"}
    # The coming market days are in the calendar of the exchange, which is known before.
    assert f"{DAYS[FIRST + 1]}" in seen and max(seen) < f"{DAYS[FIRST + 25]}"
    assert "NEWCOMER" not in text and "split" not in text.lower().replace("split_", "")


# Points 1 and 2: open one, and go on


def test_a_replay_is_marked_on_every_answer_and_in_the_database(player) -> None:
    made = player.open()
    assert made["headline"].startswith(f"Replay, evening of {DAYS[FIRST]:%d %b %Y}: Then is open")
    [row] = player.rows("SELECT kind, opened_on, is_closed FROM practice_accounts")
    assert row == {"kind": "replay", "opened_on": DAYS[FIRST], "is_closed": False}
    [day] = player.rows("SELECT day, value FROM practice_days")
    assert day == {"day": DAYS[FIRST], "value": 500_000}
    every = [player.told(player.buy()), player.do("practice.next_day"),
             player.do("practice.account"), player.do("practice.look"),
             player.do("practice.review"), player.do("practice.finish")]  # fmt: skip
    for one in every:
        assert one["headline"].startswith("Replay, evening of ") and one["data"]["replay"]
        assert any("replay of days that have been" in n for n in one["notes"])
    assert every[4]["data"]["is_evidence"] is False


def test_a_day_that_cannot_begin_a_replay_is_refused_with_the_next_one(player) -> None:
    saturday = DAYS[FIRST] - timedelta(DAYS[FIRST].weekday() + 2)
    for day, why in ((saturday, "was no market day. The next one was"),
                     (DAYS[-1], "a day of the past"), (date(2010, 1, 4), "no prices")):  # fmt: skip
        run = player.try_("practice.open", name="X", cash=1000, from_day=day)
        assert why in run["reason"], run["reason"]
    assert not player.rows("SELECT id FROM practice_accounts")


def test_a_replay_says_that_a_price_level_may_have_been_corrected_later(player) -> None:
    """Yahoo corrects old prices for a bonus or a demerger that it does not name."""
    player.open()
    assert any("can stand lower" in n for n in player.do("practice.look")["notes"])
    assert not any(
        c == "Symbol" for t in player.do("practice.look")["tables"] for c in t["columns"]
    )
    player.do("practice.open", cash=1_000, surprise=True, name="Dark")
    assert not any("can stand lower" in n
                   for n in player.do("practice.look", account="Dark")["notes"])  # fmt: skip


def test_an_order_is_filled_at_the_opening_of_the_next_day(player) -> None:
    player.open()
    order = player.told(player.buy())
    assert f"{DAYS[FIRST + 1]:%d %b %Y}" in order["headline"]
    made = player.do("practice.next_day")
    [row] = table(made, "Filled")
    opening = player.data.bars("ANTILIA", DAYS[FIRST + 1], DAYS[FIRST + 1]).last.open
    assert row[0] == f"{DAYS[FIRST + 1]}" and 0 <= row[4] / opening - 1 < 0.0008
    assert made["data"]["replay"]["evening"] == f"{DAYS[FIRST + 1]}"


def test_a_present_account_and_a_replay_never_take_each_others_way(player) -> None:
    player.do("practice.open", name="Now", cash=100_000)
    player.open()
    assert "is a replay" in player.try_("practice.catch_up", account="Then")["reason"]
    assert "of the present" in player.try_("practice.next_day", account="Now")["reason"]
    # Without a name the account of the present is meant, and for the next day the replay.
    assert player.do("practice.account")["data"]["name"] == "Now"
    assert player.do("practice.next_day")["data"]["name"] == "Then"


def test_the_check_reads_and_writes_nothing_of_the_present(player) -> None:
    player.do("risk.set_limits", account=1_000, risk_per_trade=1)
    player.open()
    before = player.rows("SELECT count(*) AS n FROM risk_checks")
    # Judged by the account of the present 10 shares would be far too many.
    assert player.buy()["status"] == "done"
    too_many = player.buy("BEEHIVE", 400)
    assert "larger than your limit" in too_many["reason"]
    without = player.buy(why="")
    assert "Written plan" in without["reason"] and "Write under Why" in without["reason"]
    assert player.rows("SELECT count(*) AS n FROM risk_checks") == before
    assert not player.rows("SELECT id FROM risk_trips")


def test_losses_of_the_replay_stop_the_next_purchase(db, founder, settings, monkeypatch) -> None:
    falls = [r if n <= FIRST else (500, 501, 380, 385, 1e6) for n, r in enumerate(flat(500))]
    data = market({"ANTILIA": falls, "BEEHIVE": flat(1000)})
    player = Player(db, founder, settings, monkeypatch, data)
    player.open()
    assert player.buy(quantity=180, give_up=480)["status"] == "done"
    made = player.do("practice.next_day")
    assert fact(made, "Money and shares") < 500_000 * 0.98
    refused = player.buy("BEEHIVE", 5)
    assert "Loss stop: the replay lost" in refused["reason"], refused["reason"]


# It stops where something needs the person


def test_it_goes_on_until_something_happens(player) -> None:
    player.open()
    limit = player.price("ANTILIA") * 0.6 // 1
    placed = player.buy(kind="limit", price=limit, give_up=limit - 50, days=7)
    assert placed["status"] == "paused"  # so far from the price is asked
    player.told(player.yes(placed))
    made = player.do("practice.next_day", until_something=True)
    assert len(made["data"]["days"]) == 7
    assert "did not reach the limit" in made["headline"]
    # Nothing waits any more, so it goes as far as one call may.
    assert len(player.do("practice.next_day", until_something=True)["data"]["days"]) == 60


def test_a_yes_that_comes_after_the_day_moved_on_places_nothing(player) -> None:
    player.open()
    limit = int(player.price("ANTILIA") * 0.6)
    run = player.buy(kind="limit", price=limit, give_up=limit - 50)
    assert run["status"] == "paused"
    player.do("practice.next_day", days=3)
    run = player.yes(run)
    assert "something changed after you were asked" in run["reason"]
    assert not player.rows("SELECT id FROM practice_orders")


def test_a_ticket_that_holds_stops_it_and_a_yes_places_the_order(player) -> None:
    player.open()
    player.do("practice.ticket", symbol="ANTILIA", side="buy", quantity=3, condition="price > 1")
    run = player.try_("practice.next_day", days=5)
    assert run["status"] == "paused"
    assert len(player.rows("SELECT day FROM practice_days")) == 2
    # Another window does not go past the question.
    assert "still waits for your yes or no" in player.try_("practice.next_day")["reason"]
    made = player.told(player.yes(run))
    assert len(made["data"]["days"]) == 1 and "the order is placed" in made["headline"]
    [order] = player.rows("SELECT first_day, state, gate FROM practice_orders")
    assert (order["first_day"], order["state"]) == (DAYS[FIRST + 2], "open")
    assert player.do("practice.next_day")["data"]["fills"]


def test_a_share_that_is_gone_is_told_once_and_the_replay_goes_on(
    db, founder, settings, monkeypatch
) -> None:
    rows = {"ANTILIA": [r if n < FIRST + 3 else None for n, r in enumerate(flat(500))],
            "BEEHIVE": flat(1000)}  # fmt: skip
    player = Player(db, founder, settings, monkeypatch, market(rows))
    player.open()
    player.buy()
    made = player.do("practice.next_day", days=30)
    assert len(made["data"]["days"]) == 7 and "has had no price since" in made["headline"]
    assert len(player.do("practice.next_day", days=5)["data"]["days"]) == 5


def test_the_price_at_which_you_give_up_stops_it(db, founder, settings, monkeypatch) -> None:
    rows = {"ANTILIA": [r if n < FIRST + 4 else (455, 460, 440, 445, 1e6)
                        for n, r in enumerate(flat(500))]}  # fmt: skip
    player = Player(db, founder, settings, monkeypatch, market(rows))
    player.open()
    player.buy(give_up=450)
    made = player.do("practice.next_day", days=20)
    assert len(made["data"]["days"]) == 4 and "you wanted to give up" in made["headline"]


def test_it_ends_at_the_present(player) -> None:
    player.open(len(DAYS) - 4)
    made = player.do("practice.next_day", days=10)
    assert len(made["data"]["days"]) == 3 and "reached the present" in made["headline"]
    assert "reached the present" in player.do("practice.next_day")["headline"]


# Nothing is done twice


def test_a_call_that_stops_in_the_middle_does_no_day_twice(player, monkeypatch) -> None:
    player.open()
    player.buy()
    real, worked = days_.work, []

    def breaks(ctx, conn, id_, day, seen):
        row = real(ctx, conn, id_, day, seen)
        worked.append(day)
        if len(worked) == 3:
            raise RuntimeError("the computer stopped")
        return row

    monkeypatch.setattr(catch_up.days, "work", breaks)
    run = player.try_("practice.next_day", days=5)
    assert run["status"] != "done" and len(player.rows("SELECT day FROM practice_days")) == 3
    with player.db.space(player.user.tenant_id) as conn:
        conn.execute("UPDATE runs SET status = 'queued' WHERE id = %s", (run["id"],))
    made = player.told(player.go_on(run))
    assert len(made["data"]["days"]) == 5
    assert worked == [DAYS[FIRST + n] for n in (1, 2, 3, 3, 4, 5)]
    assert [r["day"] for r in player.rows("SELECT day FROM practice_days ORDER BY day")] == \
        DAYS[FIRST : FIRST + 6]  # fmt: skip
    assert len(player.rows("SELECT id FROM practice_fills")) == 1


def test_two_windows_that_press_at_once_go_one_day(player) -> None:
    player.open()
    player.buy()
    made: list[dict] = []

    def press() -> None:
        made.append(player.try_("practice.next_day", after=DAYS[FIRST]))

    both = [threading.Thread(target=press) for _ in range(2)]
    for one in both:
        one.start()
    for one in both:
        one.join()
    assert [m["status"] for m in made] == ["done", "done"], [m["reason"] for m in made]
    assert len(player.rows("SELECT day FROM practice_days")) == 2
    assert len(player.rows("SELECT id FROM practice_fills")) == 1
    # A window that still shows the old evening moves nothing either.
    late = player.do("practice.next_day", after=DAYS[FIRST])
    assert not late["data"]["days"] and "already here" in late["headline"]


# The same money as in a test


def test_ten_days_give_to_the_rupee_what_a_backtest_gives(player) -> None:
    rules = rules_of(
        id="twins", title="Twins", universe={"symbols": ["ANTILIA", "BEEHIVE", "CATALYST"]},
        enter="close > lag(close, 1)", exit={"when": "close < lag(close, 1)"},
        size={"weight_percent": 30}, limits={"positions": 3, "most_in_one_percent": 100},
        costs={"broker": {"flat": 20}},
    )  # fmt: skip
    player.data.dividend("ANTILIA", DAYS[FIRST + 6], 4)
    tested = player.try_("backtest.run", strategy=spec.write(rules), start=DAYS[FIRST - 60],
                         end=DAYS[-1], cash=500_000)  # fmt: skip
    assert tested["status"] == "done", tested["reason"]
    # The first day of the test on which nothing is held and nothing was: its very first one.
    files = {r["name"].split("-")[1]: r["content"] for r in files_of(player)}
    first = DAYS.index(date.fromisoformat(files["returns"][0]["day"]))
    ten = {f"{d}" for d in DAYS[first + 1 : first + 11]}
    orders = [o for o in files["orders"] if o["day"] in ten]
    assert len(orders) > 6 and {o["side"] for o in orders} == {"buy", "sell"}

    player.do(
        "risk.set_limits",
        account=500_000,
        risk_per_trade=100,
        most_position=100,
        daily_loss=100,
        weekly_loss=100,
        monthly_loss=100,
        losing_streak=50,
        calm_hours=1,
    )
    player.do("risk.say_once", broker={"flat": 20})
    player.open(first)
    for n in range(first, first + 10):
        for o in (o for o in orders if o["day"] == f"{DAYS[n + 1]}"):
            more = {"why": "as in the test", "give_up": 1} if o["side"] == "buy" else {}
            run = player.try_("practice.order", symbol=o["share"], side=o["side"],
                              quantity=int(o["shares"]), **more)  # fmt: skip
            run = player.yes(run) if run["status"] == "paused" else run
            assert run["status"] == "done", run["reason"]
        player.do("practice.next_day")
    kept = player.rows("SELECT day, value FROM practice_days ORDER BY day")
    account = {r["day"]: D(r["account"]) for r in files["returns"]}
    assert {f"{r['day']}": r["value"] for r in kept} == {
        d: account[d] for d in [f"{DAYS[first]}", *sorted(ten)]
    }


def files_of(player: Player) -> list[dict]:
    found = player.rows("SELECT id, name FROM files")
    made = []
    for one in found:
        text = store.read(player.db, player.user.tenant_id, one["id"]).content.decode()
        made.append({"name": one["name"], "content": list(csv.DictReader(io.StringIO(text)))})
    return made


# Point 4: the review


def test_the_review_by_hand(db, founder, settings, monkeypatch) -> None:
    """One share is bought at 500 and sold at 600, one bought and kept. The index falls by a
    tenth."""
    up = [r if n <= FIRST + 1 else (600, 603, 597, 600, 1e6) for n, r in enumerate(flat(500))]
    data = market({"ANTILIA": up, "BEEHIVE": flat(1000)})
    data._rows["IN", "NIFTY50"] = bars(flat(10_000, FIRST + 1) + flat(9_000, len(DAYS) - FIRST - 1))
    for name in list(data._rules):
        if name not in ("tick.equity",):
            data._rules[name] = []
            data.set_rule(name, 0)
    player = Player(db, founder, settings, monkeypatch, data)
    player.do("risk.set_rule", rule_id="no-news", text="I do not buy on news")
    player.open(cash=100_000)
    said = [{"rule": "no-news", "answer": "followed"}]
    for run in (player.buy("ANTILIA", 20, rules=said, why="Cheap"),
                player.buy("BEEHIVE", 10, rules=said, why="Solid")):  # fmt: skip
        assert run["status"] == "done", run["reason"]
    player.do("practice.next_day", days=2)
    player.told(player.try_("practice.order", symbol="ANTILIA", side="sell", quantity=20,
                            why="Enough"))  # fmt: skip
    player.do("practice.next_day", days=2)
    made = player.do("practice.review")
    # 0.05% of slippage, on steps of 0.05: 500.25 and 1000.50 paid, 599.70 got.
    result = D(20) * (D("599.70") - D("500.25")) - D(10) * D("0.50")
    assert fact(made, "Result") == float(result)
    rows = {r[0]: r for r in table(made, "Beside doing nothing clever")}
    assert rows["The index"][1:5] == [90_000, -10_000, -10, -10]
    kept = 100_000 - 20 * 500.25 - 10 * 1000.5 + 20 * 600 + 10 * 1000
    assert rows["What you bought first, kept"][1] == kept
    trades = table(made, "Each trade and why")
    assert [r[0] for r in trades] == ["ANTILIA", "BEEHIVE"]
    assert (
        trades[0][-2:] == ["Cheap", "Enough"]
        and trades[1][-2:] == ["Solid", ""]
        and trades[1][3] == "still held"
    )
    assert table(made, "Your own rules") == [["I do not buy on news", 2, 0, 0]]
    assert "the index lost 10%" in made["headline"]


def test_the_review_counts_splits_and_dividends_of_what_was_kept(
    db, founder, settings, monkeypatch
) -> None:
    data = market({"ANTILIA": flat(500), "BEEHIVE": flat(1000)})
    data.split("ANTILIA", DAYS[FIRST + 3], 5)
    data.dividend("ANTILIA", DAYS[FIRST + 4], 2)
    player = Player(db, founder, settings, monkeypatch, data)
    player.open()
    player.buy(quantity=10)
    for _ in range(3):
        player.do("practice.next_day", days=2)
    made = player.do("practice.review")
    compared = made["data"]["compared"]
    # Nothing was sold, so keeping it is the account itself: 50 shares and 100 rupees of dividend.
    assert compared["What you bought first, kept"]["worth"] == compared["Your account"]["worth"]
    assert table(player.do("practice.account"), "Shares held")[0][1] == 50


def test_a_replay_that_ended_takes_no_order_and_stays_readable(player) -> None:
    player.open()
    player.buy()
    player.do("practice.finish")
    [order] = player.rows("SELECT state, reason FROM practice_orders")
    assert order == {"state": "cancelled", "reason": "the replay ended"}
    assert "closed" in player.buy(account="Then")["reason"]
    assert "has ended" in player.try_("practice.next_day", account="Then")["reason"]
    assert player.do("practice.review", account="Then")
    [one] = player.do("practice.accounts")["data"]["accounts"]
    assert one["has_ended"] and one["kind"] == "replay"


# Hidden


def secrets(player: Player) -> list[str]:
    [row] = player.rows("SELECT first_day, shares FROM practice_replays")
    return [f"{row['first_day']}", *(s["symbol"] for s in row["shares"].values()),
            *(s["name"] for s in row["shares"].values())]  # fmt: skip


def everything(player: Player) -> str:
    """All that is kept of the runs and in the records, but the one row that knows."""
    names = (
        "runs",
        "run_steps",
        "practice_accounts",
        "practice_orders",
        "practice_fills",
        "practice_cash",
        "practice_actions",
        "practice_days",
        "practice_tickets",
        "approvals",
    )
    return json.dumps([player.rows(f"SELECT * FROM {n}") for n in names], default=str)


def test_a_hidden_replay_tells_no_name_and_no_date_before_its_end(player, monkeypatch) -> None:
    fake = player.data
    for n, symbol in enumerate(NAMES):
        for day in range(20, 500, 40):
            fake.dividend(symbol, DAYS[day + n], 1.5)
    made = player.do("practice.open", cash=500_000, surprise=True)
    assert made["headline"].startswith("Hidden replay, evening of ")
    real = [s for s in secrets(player) if s != "NIFTY50"]
    look = player.do("practice.look")
    letters = [s for s, _ in look["data"]["shares"]]
    assert set(letters) <= set("ABCDEFGH") and len(letters) >= 4
    assert {r[2] for r in table(look, "Its shares")} == {100}
    for letter in letters[:2]:
        run = player.buy(letter, 50, give_up=90)
        assert run["status"] == "done", run["reason"]
    player.do("practice.ticket", symbol=letters[2], side="buy", quantity=5,
              condition="close > sma(close, 20) * 2")  # fmt: skip
    for _ in range(4):
        player.do("practice.next_day", days=10)
    player.do("practice.look", symbol=letters[0])
    player.do("practice.account")
    review = player.do("practice.review")
    wrong = player.buy("ANTILIA", give_up=1)
    assert "not in this replay" in wrong["reason"] or "no share called" in wrong["reason"]
    text = everything(player).replace("no share called ANTILIA", "").replace('"ANTILIA"', "")
    for secret in real:
        assert secret not in text, secret
    # When a made-up price was fetched is a day of the present and not of the replay.
    # Nor is the number of a row, which counts the steps of everybody.
    text = re.sub(r'"retrieved_at": "[^"]*"|"id": \d+', "", text)
    found = [text[max(0, m.start() - 60) : m.end() + 20] for m in YEARS.finditer(text)]
    assert not found
    assert not table(review, "What was hidden")

    end = player.do("practice.finish")
    told = table(end, "What was hidden")
    [row] = player.rows("SELECT first_day, shares FROM practice_replays")
    assert fact(end, "It really began on") == f"{row['first_day']}"
    assert not any("really" in f["label"] for f in review["facts"])
    assert {r[0]: r[1] for r in told} == {k: s["symbol"] for k, s in row["shares"].items()}
    for letter, share in row["shares"].items():
        close = fake.bars(share["symbol"], row["first_day"], row["first_day"]).last.close
        assert next(r for r in told if r[0] == letter)[3] == pytest.approx(close, abs=0.01)


def test_a_hidden_replay_makes_the_same_money_in_its_own_measure(player) -> None:
    """A share of 500 shown as 100 gains the same part of itself on each day."""
    player.do("practice.open", cash=500_000, surprise=True)
    player.do("practice.next_day", days=15)
    made = player.do("practice.look", symbol="A")
    [row] = player.rows("SELECT first_day, shift_days, shares FROM practice_replays")
    share, first = row["shares"]["A"]["symbol"], row["first_day"]
    last = date.fromisoformat(made["data"]["day"]) - timedelta(row["shift_days"])
    real = player.data.bars(share, first, last).rows
    assert len(real) == 16
    assert made["data"]["close"] == pytest.approx(100 * real[-1].close / real[0].close, abs=0.01)


# What it is


def test_no_strategy_gets_a_mandate_in_a_replay(player, owner) -> None:
    player.open()
    [row] = player.rows("SELECT id, tenant_id FROM practice_accounts")
    with pytest.raises(Exception, match="no strategy gets a mandate for a replay"):
        owner.execute(
            "INSERT INTO practice_mandates (tenant_id, account_id, version_id, approval_id, "
            "ends_on, most_order_value) VALUES (%s, %s, gen_random_uuid(), gen_random_uuid(), "
            "'2030-01-01', 1)", (row["tenant_id"], row["id"]),
        )  # fmt: skip


def test_the_new_services_are_private_and_those_that_write_say_so() -> None:
    writes = {"practice.next_day": True, "practice.finish": True, "practice.look": False,
              "practice.review": False, "practice.accounts": False}  # fmt: skip
    for name, does in writes.items():
        held = get(name)
        assert held.private and held.writes is does
        assert held.feature == "private_paper_trading"


def test_a_replay_that_ended_makes_the_saved_list_of_accounts_old(player) -> None:
    """Else the page goes on showing it as open: it reads the saved list."""
    player.open()
    listed = player.try_("practice.accounts")

    def held() -> str | None:
        return (fresh.read(player.db, player.user, listed["id"])["outdated"] or {}).get("code")

    assert held() != "your_records"
    player.do("practice.finish", account="Then")
    assert held() == "your_records"
