"""Forms as a person meets them: empty at first, typed in by hand, refused in plain words."""

from __future__ import annotations

import json
import re

import pytest

from finbuzz.services.registry import all_capabilities
from finbuzz.web import forms, typed
from finbuzz.web.services import BETTER

from .conftest import HOME
from .form_help import Blocked, Form, open_form
from .service_help import go_on, run_capability
from .test_pages_work import user_of

FOR_PROGRAMS = re.compile(
    r"Input should|valid dictionary|instance of|unable to parse|String should|pattern|"
    r"Field required|Extra inputs|validation error|\^\[|Decimal|JSON",
)
ORDER = {
    "orders.0.symbol": "INFY", "orders.0.entry": "1,500", "orders.0.stop": "1,425",
    "orders.0.quantity": "60",
}  # fmt: skip


def with_a_form() -> list:
    return [held for held in all_capabilities().values() if held.id not in BETTER]


def given(client, reply) -> dict:
    """The values that a sent form saved with its run."""
    assert reply.status_code == 303, Form(reply.text).text
    return client.get("/api" + reply.headers["location"]).json()["input"]["given"]


def said(reply) -> str:
    assert reply.status_code == 422, reply.status_code
    return re.search(r'role="alert".*?</div>', reply.text, re.DOTALL)[0]


# What a form starts with


def test_no_form_arrives_with_an_example_in_it(asha) -> None:
    for held in with_a_form():
        page = open_form(asha, held.id)
        usual = {f["path"]: f["usual"] for f in forms.leaves(forms.fields(held))}
        for name, now in page.now.items():
            if name.startswith("_") or not now:
                continue
            assert now == str(usual[name]) or (now == "on" and usual[name] is True), (held.id, name)


def test_the_example_is_one_click_away_and_marked(asha) -> None:
    for held in with_a_form():
        # The example has the id of a file or an idea that this person does not have.
        ids = {f["name"] for f in forms.fields(held) if f["widget"] in ("file", "idea")}
        if not any(v != "" for k, v in held.example.items() if k not in ids):
            continue
        first = asha.get(f"/capabilities/{held.id}").text
        assert f"/capabilities/{held.id}?example=1" in first, held.id
        page = open_form(asha, held.id, example="1")
        assert "These are not your values" in page.text, held.id
        sent = {k: v or "" for k, v in page.now.items()}
        back = forms.read(held, sent) | {k: held.example[k] for k in ids & held.example.keys()}
        assert held.takes.model_validate(back) == held.takes.model_validate(held.example), held.id


def test_the_example_is_never_saved_as_mine(asha) -> None:
    page = open_form(asha, "risk.set_limits", example="1")
    assert "still hold the example: Account" in said(page.send(asha))

    asked = open_form(asha, "risk.check_trade", example="1")
    reply = asked.send(asha, {"orders.0.symbol": "TCS", "orders.0.entry": "3000"})
    assert "Posture" in said(reply) and "Broker, flat" in said(reply)
    assert "Symbol" not in said(reply)

    again = Form(reply.text)
    assert again.now["orders.0.symbol"] == "TCS" and again.now["_mine"] is None
    assert given(asha, again.send(asha, _mine="on"))["posture"] == "NEW_ENTRY_ALLOWED"


def test_a_sum_done_with_the_example_is_called_one(asha) -> None:
    page = open_form(asha, "sums.loan", example="1")
    run = asha.get(page.send(asha).headers["location"]).text
    assert '<h1 class="question">Example: Loan payment</h1>' in run
    part = asha.get(page.send(asha, amount="100000").headers["location"]).text
    assert "Example: Loan payment" in part, "the rate and the months are still the example's"
    own = {"amount": "100000", "yearly_rate": "9", "months": "60"}
    mine = asha.get(page.send(asha, **own).headers["location"]).text
    assert "Example:" not in mine


@pytest.fixture
def me(owner, asha):
    return user_of(owner, "asha@example.com")


def test_what_was_saved_once_is_filled_in(asha, me, db) -> None:
    before = open_form(asha, "risk.position_size")
    assert before.now["account"] == "" and "account" in before.needed
    run_capability(db, me, "risk.say_once", {"broker": {"flat": 20, "depository": 15}})
    run_capability(db, me, "risk.set_limits", {"account": 500000, "risk_per_trade": 0.5})
    made = run_capability(
        db, me, "journal.new_idea", {"symbol": "TCS", "statement": "Made-up idea for a test"}
    )

    size = open_form(asha, "risk.position_size")
    assert float(size.now["broker.flat"]) == 20 and float(size.now["account"]) == 500000
    assert float(size.now["risk_percent"]) == 0.5
    assert float(open_form(asha, "risk.set_limits").now["risk_per_trade"]) == 0.5
    idea = made["result"]["payload"]["data"]["id"]
    ready = open_form(asha, "journal.ready")
    assert ready.now["idea"] == "" and idea in ready.options["idea"] and "TCS, idea" in ready.text


def test_what_was_saved_for_india_does_not_slip_into_an_american_sum(asha, me, db) -> None:
    run_capability(db, me, "risk.set_limits", {"account": 500000})
    page = open_form(asha, "risk.position_size")
    reply = page.send(asha, entry="100", stop="90", market="US")
    assert "Account; Risk percent: this is what you saved for India" in said(reply)
    assert given(asha, Form(reply.text).send(asha, _mine="on"))["market"] == "US"
    mine = page.send(asha, entry="100", stop="90", market="US", account="4000", risk_percent="2")
    assert given(asha, mine)["account"] == "4000"

    limits = open_form(asha, "risk.set_limits")
    assert "Account: this is what you saved for India" in said(limits.send(asha, market="US"))


def test_the_example_can_be_pressed_with_the_line_ends_of_a_browser(asha) -> None:
    page = open_form(asha, "journal.new_ideas", example="1")
    page.now["ideas"] = page.now["ideas"].replace("\n", "\r\n")
    assert "still hold the example: Ideas" in said(page.send(asha))


# Records and lists without JSON


def test_a_group_that_is_left_out_does_not_block_the_form(asha) -> None:
    for held in with_a_form():
        page = open_form(asha, held.id)
        top = {f["path"]: f for f in forms.fields(held)}
        for name in page.needed:
            around = top[name.split(".")[0]]
            assert around["required"], (held.id, name)
            assert not re.search(r"\.[1-9]\d*\.", name), (held.id, name)

    cost = open_form(asha, "risk.true_cost")
    with pytest.raises(Blocked, match="price, quantity"):
        cost.send(asha)
    sent = given(asha, cost.send(asha, price="1500", quantity="100"))
    assert sent["broker"] is None and sent["rates"] is None


def test_a_group_that_is_begun_must_be_whole(asha) -> None:
    page = open_form(asha, "risk.true_cost")
    assert "needed with this group" in page.text
    reply = page.send(asha, {"rates.stt_buy": "0.1"}, price="1500", quantity="100")
    assert "Rates, stt sell is needed" in said(reply)
    assert Form(reply.text).now["rates.stt_buy"] == "0.1", "what was typed stays"


def test_orders_are_typed_in_boxes_one_card_for_each(asha) -> None:
    page = open_form(asha, "risk.check_trade")
    sent = given(asha, page.send(asha, ORDER))
    [order] = sent["orders"]
    assert (order["symbol"], order["entry"], order["action"]) == ("INFY", "1500", "order")
    assert sent["posture"] == "not known" and sent["only_in_journal"] is None
    assert sent["broker"] is None and sent["open_change"] is None

    two = page.send(asha, {**ORDER, "orders.1.symbol": "TCS", "orders.1.in_plan": "on"})
    assert [o["symbol"] for o in given(asha, two)["orders"]] == ["INFY", "TCS"]
    half = said(page.send(asha, {**ORDER, "orders.1.entry": "3000"}))
    assert "Orders, row 2, symbol is needed" in half
    gap = said(page.send(asha, {**ORDER, "orders.2.symbol": "TCS"}))
    assert "row 2 is empty" in gap


def test_my_own_rules_are_asked_by_name(asha, me, db) -> None:
    assert "You have saved none yet" in open_form(asha, "risk.check_trade").text
    rule = {"rule_id": "no-first-15-minutes", "text": "I do not buy in the first 15 minutes"}
    run_capability(db, me, "risk.set_rule", rule)
    page = open_form(asha, "risk.check_trade")
    assert "I do not buy in the first 15 minutes" in page.text
    answer = {"orders.0.rules.no-first-15-minutes.answer": "followed"}
    [order] = given(asha, page.send(asha, {**ORDER, **answer}))["orders"]
    assert order["rules"] == [{"rule": "no-first-15-minutes", "answer": "followed", "note": ""}]


@pytest.mark.parametrize(
    "text",
    ["INFY | 10 | 1,400\nTCS | 5 | 3,00,000", "INFY 10 1400\nTCS 5 300000",
     "INFY,10,1400\nTCS,5,300000", "INFY\t10\t1,400\nTCS\t5\t3,00,000",
     "Quantity | Symbol | Average cost\n10 | INFY | 1400\n5 | TCS | 3,00,000",
     "| INFY | 10 | 1400 |\n| TCS | 5 | 300000 |", "INFY, 10,1400\nTCS, 5, 3,00,000"],
)  # fmt: skip
def test_holdings_are_typed_one_a_line(asha, text) -> None:
    sent = given(asha, open_form(asha, "risk.exposure").send(asha, holdings=text))
    held = [(h["symbol"], float(h["quantity"]), float(h["average_cost"])) for h in sent["holdings"]]
    assert held == [("INFY", 10, 1400), ("TCS", 5, 300000)]


def test_a_line_that_can_be_read_in_two_ways_is_asked_about(asha) -> None:
    page = open_form(asha, "risk.exposure")
    # The last one can be a cost of 1,400, or a cost of 1 and a price of 400.
    for text in ("INFY,1,400", "INFY 1,00,000 1400", "INFY, 10, 1,400"):
        assert "row 1" in said(page.send(asha, holdings=text)), text
    assert "row 2, average cost is not a number" in said(
        page.send(asha, holdings="INFY 10 1400\nTCS 5 cheap")
    )
    assert "9 values for 5 columns" in said(page.send(asha, holdings="1 2 3 4 5 6 7 8 9"))
    assert "names a column twice" in said(page.send(asha, holdings="Symbol | Symbol\nA | B"))


def test_words_without_a_mark_between_the_columns_are_not_guessed(asha) -> None:
    page = open_form(asha, "journal.new_ideas")
    reply = page.send(asha, ideas="TCS Passed a screen\nITC Passed a screen")
    assert "put | between the columns" in said(reply) and "market" not in said(reply)
    sent = given(asha, page.send(asha, ideas="TCS | Passed a screen"))
    assert [(i["symbol"], i["statement"]) for i in sent["ideas"]] == [("TCS", "Passed a screen")]


def test_a_sentence_is_not_cut_at_the_comma_of_a_number(asha) -> None:
    page = open_form(asha, "journal.new_idea")
    base = {"symbol": "INFY", "statement": "Base"}
    sent = given(
        asha, page.send(asha, wrong_if="Closes below 1,425\nResults are weak, or late", **base)
    )
    assert sent["wrong_if"] == ["Closes below 1,425", "Results are weak, or late"]
    sent = given(asha, page.send(asha, wrong_if="Closes below 1,425", **base))
    assert sent["wrong_if"] == ["Closes below 1,425"]
    about = open_form(asha, "memory.save").send(asha, text="A made-up note", about="Infosys, TCS")
    assert given(asha, about)["about"] == ["Infosys", "TCS"]


def test_one_comma_between_columns_and_one_inside_a_number(asha) -> None:
    page = open_form(asha, "risk.exposure")
    both = said(page.send(asha, holdings="INFY, 10,500"))
    assert "“INFY | 10,500” or “INFY | 10 | 500”" in both
    assert "a comma can stand inside" in said(page.send(asha, holdings="INFY 10 0,500"))
    assert typed.number("0,500") == "0,500"


def test_the_limits_are_chosen_by_me_and_not_by_the_page(asha, me, db) -> None:
    page = open_form(asha, "risk.set_limits")
    boxes = ("daily_loss", "weekly_loss", "monthly_loss", "risk_per_trade", "most_position")
    assert all(page.now[b] == "" for b in boxes) and "Left empty, 2 counts" in page.text
    sent = given(asha, page.send(asha, account="5,00,000", daily_loss="3"))
    made = run_capability(db, me, "risk.set_limits", sent)["result"]["payload"]
    [all_of_them] = [t for t in made["tables"] if t["title"] == "All your limits"]
    whose = {r[0]: r[2] for r in all_of_them["rows"]}
    assert whose["Daily loss"] == "" and whose["Weekly loss"].startswith("the usual value")


def test_what_i_said_once_is_not_said_again_by_the_page(asha, me, db) -> None:
    run_capability(db, me, "risk.say_once", {"broker": {"flat": 20, "depository": 15}})
    page = open_form(asha, "risk.say_once")
    assert page.now["broker.flat"] == ""
    assert given(asha, page.send(asha, posture="REDUCE_ONLY"))["broker"] is None


def test_a_percent_sign_is_named_as_what_is_too_much(asha) -> None:
    reply = open_form(asha, "sums.sip").send(
        asha, monthly="10,000", yearly_return="12%", months="9"
    )
    assert "Yearly return is not a number. Write the number alone, without %" in said(reply)


def test_json_still_works_in_a_box_of_rows(asha) -> None:
    rows = json.dumps([{"symbol": "INFY", "quantity": 10}])
    sent = given(asha, open_form(asha, "risk.exposure").send(asha, holdings=rows))
    assert sent["holdings"][0]["quantity"] == "10"


def test_records_in_the_journal_need_no_json(asha, me, db) -> None:
    made = run_capability(
        db, me, "journal.new_idea",
        {"symbol": "INFY", "statement": "Made-up idea", "planned_entry": 1500, "stop": 1425},
    )  # fmt: skip
    idea = made["result"]["payload"]["data"]["id"]
    page = open_form(asha, "journal.entry", idea=idea)
    assert page.now["idea"] == idea and {"deal.quantity", "deal.price", "deal.day"} <= page.needed
    deal = {"deal.quantity": "60", "deal.price": "1,500", "deal.day": "2026-12-01"}
    assert given(asha, page.send(asha, deal))["deal"]["price"] == "1500"

    many = "TCS | Made-up idea one\nWIPRO | Made-up idea two"
    ideas = given(asha, open_form(asha, "journal.new_ideas").send(asha, ideas=many))["ideas"]
    assert [i["symbol"] for i in ideas] == ["TCS", "WIPRO"]


# Numbers and refusals


@pytest.mark.parametrize(
    ("text", "value"),
    [("50,00,000", "5000000"), ("₹ 5,00,000.50", "500000.50"), ("500,000", "500000"),
     ("-1,234", "-1234"), ("1,23", "1,23"), ("12,34,5", "12,34,5"), ("1,00,00,000", "10000000"),
     ("5 lakh", "500000"), ("0.5", "0.5"), ("1e5", "1e5"), ("", "")],
)  # fmt: skip
def test_commas_as_people_write_them(text, value) -> None:
    assert typed.number(text) == value


def test_an_indian_amount_in_a_box(asha) -> None:
    page = open_form(asha, "sums.loan")
    assert (
        given(asha, page.send(asha, amount="50,00,000", yearly_rate="8.5", months="240"))["amount"]
        == 5000000
    )
    wrong = page.send(asha, amount="50,00", yearly_rate="-5", months="2.5")
    text = said(wrong)
    assert "Amount is not a number" in text and "Yearly rate must be 0 or more" in text
    assert "Months is not a whole number" in text


def test_every_refusal_is_in_plain_words(asha) -> None:
    for held in with_a_form():
        page = open_form(asha, held.id)
        for odd in ("@@ !", "-7", "x" * 3):
            sent = {
                k: odd for k, v in page.now.items()
                if not k.startswith("_") and k not in page.options and v is not None
            }  # fmt: skip
            sent |= {f"{k}.0.symbol": odd for k in ("orders",) if f"{k}.0.symbol" in page.now}
            reply = asha.post(page.action, data=sent, headers={"Origin": HOME})
            if reply.status_code == 303:
                continue
            assert reply.status_code == 422, (held.id, reply.status_code)
            found = FOR_PROGRAMS.search(said(reply))
            assert not found, (held.id, odd, said(reply))


def test_the_api_says_the_same_and_keeps_the_path(asha) -> None:
    reply = asha.post(
        "/api/capabilities/risk.true_cost/runs",
        json={"given": {"price": 1500, "quantity": 10, "broker": 20}}, headers={"Origin": HOME},
    )  # fmt: skip
    [problem] = reply.json()["detail"]
    assert problem["field"] == "broker"
    assert "is one group of values: percent, most, flat" in problem["problem"]
    name = {"rule_id": "No Trade!", "text": "Made-up rule"}
    reply = asha.post(
        "/api/capabilities/risk.set_rule/runs", json={"given": name}, headers={"Origin": HOME}
    )
    assert "small letters, digits and -" in reply.json()["detail"][0]["problem"]


def test_nobody_sees_what_another_saved(asha, ravi, me, db) -> None:
    run_capability(db, me, "risk.set_limits", {"account": 777777})
    run_capability(db, me, "journal.new_idea", {"symbol": "ZEEL", "statement": "Made-up secret"})
    for name in ("risk.position_size", "risk.set_limits", "risk.check_trade", "journal.idea"):
        page = ravi.get(f"/capabilities/{name}").text
        assert "777777" not in page and "ZEEL" not in page, name
        assert "777777" in asha.get("/capabilities/risk.set_limits").text


def test_a_form_that_was_filled_in_gives_a_right_result(asha, me, db) -> None:
    """From the empty boxes to the figure: 1% of 5 lakh over 75 rupees is 66 shares."""
    page = open_form(asha, "risk.position_size")
    values = {"account": "5,00,000", "entry": "1,500", "stop": "1,425", "price_step": "0.05"}
    rates = {"stt_buy": "0", "stt_sell": "0", "exchange": "0", "sebi": "0", "stamp_buy": "0",
             "gst": "0"}  # fmt: skip
    reply = page.send(asha, {f"rates.{k}": v for k, v in rates.items()} | {"broker.flat": "0"},
                      **values)  # fmt: skip
    run_id = reply.headers["location"].rsplit("/", 1)[1]
    run = go_on(db, me, run_id)
    assert "66 shares" in run["result"]["payload"]["headline"], run
    assert "66 shares" in asha.get(reply.headers["location"]).text
