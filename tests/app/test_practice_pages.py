"""The whole way in the running app, on pages: open, allow, order, bring up to date, stop, ticket.

The prices are made up. The clock, the forms, the clicks and the records are the real ones.
"""

from __future__ import annotations

import html
import re

import pytest

from .conftest import HOME
from .form_help import open_form
from .practice_help import DAYS, flat
from .service_help import go_on
from .test_pages_work import user_of
from .test_practice_service import World

ORIGIN = {"Origin": HOME}


class Browser(World):
    """The person clicks; what the worker does in between is done here."""

    page = ""

    def __init__(self, client, *about) -> None:
        self.client = client
        super().__init__(*about)

    def fill(self, name: str, more: dict | None = None, /, **typed: str) -> str:
        reply = open_form(self.client, name).send(self.client, more, **typed)
        assert reply.status_code == 303, reply.text
        return self.see(reply.headers["location"])

    def see(self, where: str) -> str:
        self.where = where
        go_on(self.db, self.user, where.rsplit("/", 1)[1], data=self.data)
        return self.read(where)

    def read(self, where: str) -> str:
        text = html.unescape(re.sub(r"<[^>]+>", " ", self.client.get(where).text))
        self.page = " ".join(text.split())
        return self.page

    def click(self, answer: str = "yes") -> str:
        [asked] = set(re.findall(r'action="(/approvals/[^"]+)"', self.client.get(self.where).text))
        reply = self.client.post(asked, data={"answer": answer}, headers=ORIGIN)
        assert reply.status_code == 303
        return self.see(self.where)


@pytest.fixture
def me(asha, owner, db, settings, monkeypatch) -> Browser:
    rows = {
        "INFY": flat(1500, 30), "THIN": flat(50, 30, volume=1000),
        "TCS": flat(3000, 14) + flat(3100, 16),
    }  # fmt: skip
    return Browser(asha, db, user_of(owner, "asha@example.com"), settings, monkeypatch, rows)


def test_the_whole_way(me, owner) -> None:
    page = me.fill("practice.open", name="Main", cash="500000")
    assert "Main is open with ₹5,00,000 of virtual money" in page
    assert "Orders are stopped until you allow them on the Stop page" in page
    links = me.client.get(me.where).text
    assert 'href="/capabilities/risk.allow_orders"' in links

    # It cannot be worked round.
    order = {"symbol": "INFY", "side": "buy", "quantity": "10", "give_up": "1425", "in_plan": "on"}
    assert "nobody has allowed orders yet" in me.fill("practice.order", **order)
    me.fill("risk.allow_orders", reason="Checked, all is well")
    assert "Orders are allowed again" in me.click()
    assert "save your risk limits first" in me.fill("practice.order", **order)
    me.fill("risk.set_limits", account="500000")
    me.words()
    page = me.fill("practice.order", **order)
    assert f"waits for the next market day, {DAYS[11]:%d %b %Y}" in page

    me.at(11)
    page = me.fill("practice.catch_up")
    assert "Main is up to date after 2 market days. 1 order filled, fully or in part" in page
    assert "15,007.50" in page and "Brokerage" in page and "Stamp duty" in page
    page = me.fill("practice.account")
    [cash] = {r["cash"] for r in me.rows_of(
        "SELECT cash FROM practice_days ORDER BY day DESC LIMIT 1")}  # fmt: skip
    [fill] = me.rows_of("SELECT * FROM practice_fills")
    assert cash == 500_000 - 10 * fill["price"] - fill["charges_total"]
    assert fill["charges_total"] == sum(map(type(cash), fill["charges"].values()))

    before = me.rows_of("SELECT * FROM practice_cash ORDER BY id")
    assert "is up to date: every market day until" in me.fill("practice.catch_up")
    assert me.rows_of("SELECT * FROM practice_cash ORDER BY id") == before

    # The emergency stop, on its own page.
    reply = me.client.post("/stop", data={"reason": "Strange prices"}, headers=ORIGIN)
    assert reply.status_code == 303, reply.text
    me.words()
    page = me.fill("practice.order", **order)
    assert "the order was not placed: all orders are stopped: Strange prices" in page
    me.fill("risk.allow_orders", reason="All is well again")
    me.click()
    # The shares that are held have no stop, so this one is asked about first.
    page = me.fill("practice.order", **{**order, "quantity": "5"})
    assert "has no stop" in page
    page = me.click()
    assert "Your order to buy 5 INFY waits" in page
    number = re.search(r"Number (?:names it when you cancel it )?([0-9a-f]{8})", page)
    assert number, page
    assert "is cancelled" in me.fill("practice.cancel", number=number[1])

    # A ticket: it asks on the first day its condition holds, and only a yes places the order.
    page = me.fill("practice.ticket", symbol="TCS", side="buy", quantity="10",
                   condition="close > sma(close, 5)")  # fmt: skip
    assert "Finbuzz asks you whether to buy 10 TCS" in page
    me.at(13)
    me.fill("practice.catch_up")
    assert len(me.rows_of("SELECT id FROM practice_orders WHERE symbol = 'TCS'")) == 0
    me.at(14)
    page = me.fill("practice.catch_up")
    assert "held on the last close" in page and "Place the practice order to buy 10 TCS" in page
    page = me.click()
    [ticket] = me.rows_of("SELECT state, reason FROM practice_tickets")
    assert ticket["state"] == "placed", page
    assert "order placed" in page, page
    [placed] = me.rows_of("SELECT * FROM practice_orders WHERE symbol = 'TCS'")
    assert (placed["first_day"], placed["state"]) == (DAYS[15], "open")
    page = me.fill("practice.account")
    assert "Orders that wait" in page and "buy 10 TCS" in page


def test_a_wrong_order_is_told_in_the_form(me) -> None:
    form = open_form(me.client, "practice.order")
    reply = form.send(me.client, symbol="INFY", side="buy", quantity="10", kind="limit")
    assert reply.status_code == 422 and "a limit order needs its price" in reply.text
    form = open_form(me.client, "practice.ticket")
    reply = form.send(me.client, symbol="INFY", side="buy", quantity="1", condition="close")
    assert reply.status_code == 422 and "true or false" in html.unescape(reply.text)


def test_the_forms_start_empty(me) -> None:
    form = open_form(me.client, "practice.order")
    assert not any(form.now[n] for n in ("symbol", "quantity", "give_up", "price", "account"))
    form = open_form(me.client, "practice.open")
    assert not form.now["name"] and not form.now["cash"]


def test_a_practice_account_is_chosen_and_not_typed(me) -> None:
    me.fill("practice.open", name="Second", cash="50000")
    names = open_form(me.client, "practice.order").options["account"]
    assert "" in names and "Second" in names
