# ruff: noqa: F811
"""The replay under the same rules as the other practice accounts: prices that no model may see
stay closed in it, and what was ordered on one evening counts together. All prices are made up."""

from __future__ import annotations

import json
from functools import partial

import pytest

from finbuzz.core.contracts import Rights
from finbuzz.files import store as files

from . import test_practice_replay
from .fake_data import FakeData
from .fakes import Fake
from .service_help import run_capability
from .test_practice_replay import DAYS, FIRST, NAMES, Player, flat, market
from .test_rights_travel import web  # noqa: F401

CLOSED = Rights(store=True, display_owner=True, derive=True, paper_trading=True,
                display_others=False, ai_process=False)  # fmt: skip
TABLES = ("practice_accounts", "practice_replays", "practice_days", "practice_orders",
          "practice_fills", "practice_cash")  # fmt: skip


def of_closed_prices(db, user, settings, monkeypatch) -> Player:
    with monkeypatch.context() as only_here:
        only_here.setattr(test_practice_replay, "FakeData", partial(FakeData, rights=CLOSED))
        fake = market()
    return Player(db, user, settings, monkeypatch, fake)


def ask(player: Player, name: str, **given) -> tuple[str, dict]:
    """What a model was sent when it was asked to explain, and the run."""
    groq = Fake("It went well.")
    run = run_capability(player.db, player.user, name, given, data=player.data, explain=True,
                         groq=groq)  # fmt: skip
    assert run["status"] == "done", run["reason"]
    return " ".join(f"{r.messages}" for _, r in groq.seen), run


def is_closed(run: dict) -> bool:
    return any(not s["rights"]["ai_process"] for s in run["result"]["sources"])


@pytest.mark.parametrize("hidden", [False, True])
def test_a_replay_at_closed_prices_stays_closed(db, founder, settings, monkeypatch, hidden):
    player = of_closed_prices(db, founder, settings, monkeypatch)
    player.do("practice.open", cash=500_000,
              **({"surprise": True} if hidden else {"from_day": DAYS[FIRST]}))  # fmt: skip
    share = "A" if hidden else "ANTILIA"
    assert player.buy(share, give_up=90 if hidden else 1)["status"] in ("done", "paused")
    player.do("practice.next_day")
    for table in TABLES:
        for row in player.rows(f"SELECT made_from FROM {table}"):
            assert row["made_from"], table
            assert not any(s["rights"]["ai_process"] for s in row["made_from"]), table
            # The row that keeps the secret may name it; its sources never do.
            if hidden:
                assert not any(n in json.dumps(row["made_from"]) for n in NAMES), table
    worth = f"{player.rows('SELECT value FROM practice_days ORDER BY day DESC')[0]['value']}"
    for name in ("practice.accounts", "practice.account", "practice.review", "practice.look"):
        sent, run = ask(player, name)
        assert is_closed(run), name
        assert worth not in sent and "500,0" not in sent, name


def test_a_replay_that_ended_follows_the_rule_of_its_file(player, owner, web) -> None:
    player.open()
    made = files.save(player.db, player.user, "cash.csv", b"a,b\n1,2\n", privacy="model")
    file = json.dumps([{
        "provider": "you", "dataset": f"your {made.kind} file {f'{made.id}'[:8]}",
        "licence_id": "own", "retrieved_at": "2026-01-01T00:00:00Z",
        "rights": {"store": True, "display_owner": True, "derive": True, "ai_process": True},
    }])  # fmt: skip
    owner.execute("ALTER TABLE practice_replays NO FORCE ROW LEVEL SECURITY")
    owner.execute("UPDATE practice_replays SET made_from = %s::jsonb", (file,))
    owner.execute("ALTER TABLE practice_replays FORCE ROW LEVEL SECURITY")
    player.do("practice.finish")
    files.set_privacy(web, player.user, made.id, "local")
    [row] = player.rows("SELECT made_from, ended_at FROM practice_replays")
    [one] = [s for s in row["made_from"] if s["dataset"].startswith("your ")]
    assert row["ended_at"] and one["rights"]["ai_process"] is False
    with pytest.raises(Exception, match="a replay that ended stays so"):
        owner.execute("ALTER TABLE practice_replays NO FORCE ROW LEVEL SECURITY")
        owner.execute("UPDATE practice_replays SET ended_at = NULL")
    owner.execute("ALTER TABLE practice_replays FORCE ROW LEVEL SECURITY")


@pytest.fixture
def player(db, founder, settings, monkeypatch) -> Player:
    rows = {name: flat(500) for name in NAMES}
    return Player(db, founder, settings, monkeypatch, market(rows))


def bought(player: Player, symbol: str) -> dict:
    """About 0.9% of the account is lost at the stop: inside the limit of a trade."""
    return player.buy(symbol, 90, give_up=450)


def test_purchases_of_one_evening_count_together_in_a_replay(player) -> None:
    player.open()
    assert bought(player, "ANTILIA")["status"] == "done"
    assert bought(player, "BEEHIVE")["status"] == "done"
    third = bought(player, "CATALYST")
    assert third["status"] == "paused"
    [asked] = player.rows("SELECT says FROM approvals")
    assert "with your other practice orders" in asked["says"]


def test_purchases_of_an_earlier_evening_count_no_more(player) -> None:
    """They were saved at an hour of the present, and that is after every evening of a replay."""
    player.open()
    for symbol in ("ANTILIA", "BEEHIVE"):
        assert bought(player, symbol)["status"] == "done"
    player.do("practice.next_day")
    assert bought(player, "CATALYST")["status"] == "done"


def test_orders_of_a_replay_and_of_the_present_do_not_narrow_each_other(player) -> None:
    player.do("practice.open", name="Now", cash=500_000)
    player.open()
    for symbol in ("ANTILIA", "BEEHIVE"):
        assert player.buy(symbol, 90, give_up=450, account="Then")["status"] == "done"
    player.do("practice.open", name="Later", cash=500_000, from_day=DAYS[FIRST])
    run = player.buy("CATALYST", 90, give_up=450, account="Later")
    assert run["status"] == "done", run["reason"]
