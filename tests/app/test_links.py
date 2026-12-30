"""What a result shows leads on: ids, symbols and pages are links, days are written as in India."""

from __future__ import annotations

import html
import re
from datetime import date

import pytest
from fastapi.testclient import TestClient

from finbuzz.capabilities import catalogue
from finbuzz.services.registry import by_service, get
from finbuzz.web.leads import cell, cells
from finbuzz.web.render import model_text, named

from .conftest import HOME
from .fake_data import FakeData
from .form_help import open_form
from .memory_help import home  # noqa: F401
from .service_help import run_capability
from .test_pages_work import me  # noqa: F401

IDEA = {"symbol": "INFY", "statement": "A base", "kind": "breakout", "planned_entry": 100,
        "stop": 95, "target": 120}  # fmt: skip


@pytest.fixture
def data() -> FakeData:
    made = FakeData(today=date(2026, 6, 30))
    made.share("INFY", start=date(2026, 1, 1), days=100, price=100, trend=0.1, name="Infosys")
    made.share("M&M", start=date(2026, 1, 1), days=100, price=100, name="Mahindra")
    made.share("AAPL", start=date(2026, 1, 1), days=100, price=100, name="Apple", market="US")
    return made


def seen(browser, run: dict) -> str:
    assert run["result"]["payload"], run["result"]
    return browser.get(f"/runs/{run['id']}").text


def test_a_new_idea_leads_to_its_next_step(asha, me, db, data) -> None:  # noqa: F811
    run = run_capability(db, me, "journal.new_idea", IDEA, data=data)
    idea = run["result"]["payload"]["data"]["id"]
    assert f'href="/capabilities/journal.idea?idea={idea}"' in seen(asha, run)
    form = open_form(asha, "journal.idea", idea=idea)
    assert form.now["idea"] == idea
    every = run_capability(db, me, "journal.ideas", {}, data=data)
    assert f"journal.idea?idea={idea}" in seen(asha, every)


def test_a_rule_leads_to_the_page_behind_it(asha, me, db, data) -> None:  # noqa: F811
    data.set_rule("stt.delivery.buy", 0.1, unit="percent of value")
    asked = {"question": "stt.delivery.buy", "on": "2025-03-01"}
    page = html.unescape(seen(asha, run_capability(db, me, "data.rule", asked, data=data)))
    assert "/capabilities/research.rule_page?rule=stt.delivery.buy&on=2025-03-01" in page
    form = open_form(asha, "research.rule_page", rule="stt.delivery.buy", on="2025-03-01")
    assert (form.now["rule"], form.now["on"]) == ("stt.delivery.buy", "2025-03-01")
    # A link cannot put a sentence into the box.
    assert open_form(asha, "research.rule_page", rule="I agree to all").now["rule"] == ""


def test_notes_lead_to_their_history_and_a_pair_to_its_choice(asha, me, db, home) -> None:  # noqa: F811
    for n in (5, 8):
        run_capability(db, me, "memory.save", {"text": f"My stop for swing trades is {n}%"})
    page = seen(asha, run_capability(db, me, "memory.tidy", {}))
    way = re.search(r"/capabilities/memory\.both_right\?first=(\w{8})&amp;second=(\w{8})", page)
    form = open_form(asha, "memory.both_right", first=way[1], second=way[2])
    assert (form.now["first"], form.now["second"]) == way.groups()
    page = seen(asha, run_capability(db, me, "memory.search", {"question": "stop swing trades"}))
    assert f"/capabilities/memory.history?note={way[1]}" in page


def test_a_source_is_named_once() -> None:
    repo, own = [{"provider": p, "dataset": d} for p, d in (("rulebook", "repo"), ("you", "it"))]
    assert named([repo, own, repo, repo]) == ["rulebook, repo", "you, it"]


def test_a_skill_file_is_uploaded_and_not_typed(asha) -> None:
    answer = asha.get("/capabilities/studio.import_skill", follow_redirects=False)
    assert (answer.status_code, answer.headers["location"]) == (303, "/skills")
    assert 'type="file"' in asha.get("/skills").text


def test_a_symbol_leads_to_its_prices_in_its_own_market(asha, me, db, data) -> None:  # noqa: F811
    page = seen(asha, run_capability(db, me, "data.find", {"text": "Mahindra"}, data=data))
    assert 'href="/capabilities/data.prices?symbol=M%26M"' in page
    page = seen(asha, run_capability(db, me, "data.find", {"text": "Apple"}, data=data))
    assert "data.prices?symbol=AAPL&amp;market=US" in page
    form = open_form(asha, "data.prices", symbol="AAPL", market="US")
    assert (form.now["symbol"], form.now["market"]) == ("AAPL", "US")
    odd = open_form(asha, "data.prices", symbol="INFY", market="Buy now")
    assert odd.now["market"] == "IN", "a link can only choose what the form offers"


def test_a_promised_chart_is_there(asha, me, db, data) -> None:  # noqa: F811
    given = {"symbol": "INFY", "end": "2026-05-01"}
    page = seen(asha, run_capability(db, me, "data.prices", given, data=data))
    main = page.split("<main>")[1].split("</main>")[0]
    assert "<svg" in main and "Closing price" in main and "<script" not in main


@pytest.mark.parametrize(
    ("value", "name", "shown"),
    [("2026-12-23", "Day", "23 Dec 2026"),
     ("2026-12-23T18:40:00+00:00", "At", "24 Dec 2026, 00:10"),
     ("2026-13-45", "Day", "2026-13-45"), ("not matched", "Matched to", "not matched"),
     (None, "Until", "still holds"), (None, "Stop", "not known"), (12345.5, "Price", "12,345.50"),
     ("<b>x</b>", "Text", "&lt;b&gt;x&lt;/b&gt;"),
     ("javascript:alert(1)", "Official page", "javascript:alert(1)"),
     ("http://plain.example/a", "Page", "http://plain.example/a"),
     ("https://a.example/x\" onclick=\"y", "Page", "https://a.example/x&#34; onclick=&#34;y"),
     ("INFY", "Name", "INFY"), ('X" onx="', "Symbol", "X&#34; onx=&#34;"),
     ("TRADING_ALLOWED", "Decision", "Trading allowed"), ("NO_GO", "Result", "No go"),
     ("FY2026-27", "Period", "FY2026-27"), (2025, "Year", "2025"), (True, "Seen", "yes")],
)  # fmt: skip
def test_a_value_is_shown_plainly_and_never_runs(value, name, shown) -> None:
    from markupsafe import escape

    assert str(escape(cell(value, name))) == shown


def test_an_official_page_is_a_link_that_tells_nothing_about_you() -> None:
    made = str(cell("https://incometax.gov.in/a?b=1&c=2", "Official page"))
    assert made.startswith('<a href="https://incometax.gov.in/a?b=1&amp;c=2"')
    assert 'rel="noreferrer noopener"' in made


def test_names_of_services_lead_to_them() -> None:
    table = {"columns": ["Method", "Done by Finbuzz"], "units": []}
    first, second = map(str, cells(["position-sizer", "risk.position_size, risk.rules"], table))
    assert 'href="/skills/position-sizer"' in first
    assert 'href="/capabilities/risk.position_size"' in second and "risk.rules</a>" in second
    assert str(cell("risk.nothing", "Name")) == "risk.nothing"


# A wrong address


def test_a_wrong_address_is_a_page_with_the_menu(asha: TestClient, client) -> None:
    for path in ("/nothing", "/capabilities/risk.nothing", "/items/nothing", "/skills/nothing",
                 "/runs/00000000-0000-4000-8000-000000000000", "/gym/not-an-id"):  # fmt: skip
        reply = asha.get(path)
        assert reply.status_code == 404, path
        assert "There is no such page" in reply.text and 'href="/services"' in reply.text, path
        assert "default-src" in reply.headers["Content-Security-Policy"]
    stranger = TestClient(client.app, base_url=HOME).get("/nothing")
    assert stranger.status_code == 404 and "/services" not in stranger.text
    for path in ("/api/nothing", "/api/items/nothing"):
        assert asha.get(path).json().keys() == {"detail"}


def test_a_form_that_is_refused_still_says_why(asha) -> None:
    reply = asha.post("/exams", data={"task_class": "x"}, headers={"Origin": HOME})
    assert reply.status_code == 422 and reply.json()["detail"]


# From an item to what works


def test_an_item_leads_to_the_services_that_carry_it(asha) -> None:
    page = asha.get("/items/skill:position-sizer").text
    assert 'href="/capabilities/risk.position_size"' in page
    known = set(catalogue.items())
    carried = {key for held in by_service().values() for c in held for key in c.items} & known
    listed = html.unescape(asha.get("/items").text)
    assert f"{len(carried)} have a service that works today" in listed
    assert get("risk.position_size").title in page


# What a model wrote


def test_a_table_and_western_commas_of_a_model_are_shown_as_a_person_reads_them() -> None:
    rows = "| **A** | ₹1,043,391 |\n| B<br> | $1,500,000 |"
    text = f"Two loans:\n| Loan | Payment |\n|---|---:|\n{rows}\nDone."
    shown = str(model_text(text))
    assert "<table>" in shown and "<th" in shown and "|" not in shown
    assert "₹10,43,391" in shown and "$1,500,000" in shown
    assert "B&lt;br&gt;" in shown and "<strong>A</strong>" in shown and shown.endswith("Done.")
    assert "a | b" in str(model_text("a | b")), "one line with a bar is no table"
    assert "₹1,50,000" in str(model_text("₹1,50,000")) and "₹150" in str(model_text("₹150"))


def test_no_list_offers_a_server_for_other_programs(asha) -> None:
    """The founder took it out of this Finbuzz. The inventory of ideas still holds it."""
    keys = {i["key"] for i in asha.get("/api/items").json()["items"]}
    assert len(keys) == len(catalogue.items()) - 1 and "X-PF-09" not in keys
    assert "Remote MCP server" not in asha.get("/items").text
