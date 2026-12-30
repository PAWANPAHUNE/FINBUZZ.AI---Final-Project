"""A saved portfolio is chosen from a list in every form, and never typed from memory."""

from __future__ import annotations

import re

import pytest

from finbuzz.core.identity import User
from finbuzz.services.portfolio import store
from finbuzz.services.registry import all_capabilities
from finbuzz.web import forms

from .conftest import HOME
from .form_help import open_form
from .portfolio_help import saved
from .test_forms import given, said

ROWS = [
    {"symbol": "INFY", "quantity": 10, "average_cost": 1400, "account": "Zerodha"},
    {"symbol": "ITC", "quantity": 5, "average_cost": 400, "account": "Groww"},
]


def _user(owner, email: str) -> User:
    row = owner.execute("SELECT id, tenant_id FROM auth.users WHERE email = %s", (email,))
    return User(*row.fetchone(), email, "founder")


@pytest.fixture
def me(asha, owner) -> User:
    return _user(owner, "asha@example.com")


@pytest.fixture
def save(asha, me, db):
    """Made-up holdings that Asha said yes to."""

    def make(name: str = "Main", **more) -> dict:
        return saved(db, asha.app.state.db, me, name, **({"holdings": ROWS} | more))

    return make


def _text(page: str, name: str) -> str:
    return re.search(rf'<select name="{name}".*?</select>', page, re.DOTALL)[0]


def test_every_service_that_works_on_a_saved_portfolio_lets_you_choose_it(asha) -> None:
    """A name in a free box is a slip of the pen away from "there is no such portfolio"."""
    new = {"portfolio.save", "portfolio.draft"}  # Here the name may be a new one.
    for held in all_capabilities().values():
        for field in forms.leaves(forms.fields(held)):
            named = field["name"] in ("portfolio", "plan") and field["widget"] != "number"
            if named and held.id not in new:
                assert field["widget"] == "portfolio", (held.id, field["path"])
            if field["name"] == "account" and field["usual"] == "":
                assert field["widget"] == "account", held.id


def test_the_list_shows_version_and_day_and_starts_with_the_usual_one(asha, save) -> None:
    save("Family")
    save("Main", counted_on="2026-10-01")
    page = open_form(asha, "portfolio.health")
    assert page.options["portfolio"] == ["", "Family", "Main", "*"]
    assert page.now["portfolio"] == "Main"
    assert "Main, version 1, counted on 01 Oct 2026" in page.text
    assert "All portfolios together" in page.text


def test_the_only_portfolio_is_chosen_whatever_its_name_is(asha, save) -> None:
    save("Family")
    page = open_form(asha, "portfolio.health")
    assert page.now["portfolio"] == "Family" and "*" not in page.options["portfolio"]


def test_of_two_with_other_names_none_is_chosen_for_me(asha, save) -> None:
    save("Family")
    save("Old demat")
    assert open_form(asha, "portfolio.health").now["portfolio"] == ""


def test_where_holdings_can_be_typed_no_portfolio_is_chosen_for_me(asha, save) -> None:
    save()
    page = open_form(asha, "risk.exposure")
    assert page.now["portfolio"] == "" and "Main" in page.options["portfolio"]


def test_the_choice_reaches_the_run(asha, save) -> None:
    save()
    sent = open_form(asha, "risk.exposure").send(asha, portfolio="Main", account="Groww")
    asked = given(asha, sent)
    assert (asked["portfolio"], asked["account"]) == ("Main", "Groww")


def test_the_accounts_of_the_portfolios_can_be_chosen(asha, save) -> None:
    save()
    page = open_form(asha, "portfolio.health")
    assert page.options["account"] == ["", "Groww", "Zerodha"] and page.now["account"] == ""


def test_without_a_portfolio_the_form_says_where_to_start(asha) -> None:
    page = asha.get("/capabilities/portfolio.health").text
    assert "You have saved no portfolio yet" in page
    assert 'href="/capabilities/portfolio.save"' in page


def test_the_portfolios_of_another_person_are_not_in_the_list(ravi, asha, save) -> None:
    save("Ashas own")
    for page in ("/capabilities/portfolio.health", "/workflows/portfolio-weekly"):
        shown = ravi.get(page).text
        assert "Ashas own" not in shown and "Zerodha" not in shown


def test_a_deleted_portfolio_is_gone_from_the_list(asha, save, me, db) -> None:
    from .portfolio_help import answer
    from .service_help import run_capability

    save("Family")
    run = run_capability(db, me, "portfolio.delete", {"name": "Family"})
    answer(db, asha.app.state.db, me, run)
    assert open_form(asha, "portfolio.health").options["portfolio"] == [""]


def test_one_that_cannot_be_opened_is_still_named(asha, save, monkeypatch) -> None:
    """Without the key nothing of it can be read, but it did not vanish."""
    save()

    def shut(*_: object) -> dict:
        raise store.files.Locked("the key is not there")

    monkeypatch.setattr(store.files, "unseal", shut)
    page = open_form(asha, "portfolio.health")
    assert "Main, version 1, which cannot be opened now" in page.text


# Workflow pages


def _start(browser, workflow_id: str, **sent):
    return browser.post(f"/workflows/{workflow_id}", data=sent, headers={"Origin": HOME})


def test_a_workflow_lets_me_choose_as_well(asha, save) -> None:
    save()
    page = asha.get("/workflows/portfolio-weekly").text
    assert '<option value="Main" selected>' in _text(page, "portfolio")
    assert "counted on" in _text(page, "portfolio")


def test_a_workflow_page_keeps_all_that_was_typed(asha, save) -> None:
    save()
    sent = _start(asha, "portfolio-build", portfolio="Main", limits="group | banks | many",
                  words="not more than a fifth in banks", name="Autumn")  # fmt: skip
    assert "Limits, row 1, most: this is not a number" in said(sent)
    for kept in ("group | banks | many", "not more than a fifth in banks", 'value="Autumn"'):
        assert kept in sent.text
    assert '<option value="Main" selected>' in _text(sent.text, "portfolio")


def test_limits_are_typed_as_rows_and_not_as_code(asha, save) -> None:
    save()
    page = asha.get("/workflows/portfolio-build").text
    assert "{" not in re.sub(r"<style.*?</style>|<script.*?</script>", "", page, flags=re.DOTALL)
    sent = _start(asha, "portfolio-build", portfolio="Main",
                  limits="what | name | most\none holding | | 15\ngroup | banks | 20")  # fmt: skip
    assert sent.status_code == 303, sent.text
    asked = asha.get("/api" + sent.headers["location"]).json()["input"]["given"]
    assert asked["limits"] == [
        {"what": "one_holding", "most": 15}, {"what": "group", "name": "banks", "most": 20},
    ]  # fmt: skip


def test_the_language_of_a_report_is_ticked(asha, save) -> None:
    save()
    page = asha.get("/workflows/report-portfolio").text
    assert re.search(r'name="languages\.hi" checked> Hindi', page)
    sent = _start(asha, "report-portfolio", portfolio="Main", **{"languages.en": "on"})
    asked = asha.get("/api" + sent.headers["location"]).json()["input"]["given"]
    assert asked["languages"] == ["en"]
    none = _start(asha, "report-portfolio", portfolio="Main")
    assert "Languages: this needs at least 1" in said(none)


# From a result to the next step


def test_a_result_leads_to_its_report_and_a_plan_to_its_saving(asha, me, db, save) -> None:
    from .portfolio_help import market
    from .service_help import run_capability

    data = market()
    save()
    asked = {"limits": [{"what": "one_holding", "most": 60}], "shares": ["SBIN"]}
    run = run_capability(db, me, "portfolio.build", asked, data=data)
    assert run["result"]["payload"], run["reason"]
    page = asha.get(f"/runs/{run['id']}").text
    for service in ("portfolio.save_plan", "report.make"):
        where = f"/capabilities/{service}?run={run['id']}"
        assert f'href="{where}"' in page, service
        form = asha.get(where).text
        assert f'value="{run["id"]}"' in form
    made = run_capability(db, me, "report.make", {"run": str(run["id"]), "pdf": False}, data=data)
    page = asha.get(f"/runs/{made['id']}").text
    proof = made["result"]["payload"]["data"]["proof"]
    assert f'href="/capabilities/report.verify?file={proof}"' in page
    # The files of the report open with a click, too.
    assert len(re.findall(r'<a href="/files/[0-9a-f-]{36}">open</a>', page)) == 3
    assert f'<option value="{proof}" selected>' in asha.get(
        f"/capabilities/report.verify?file={proof}").text  # fmt: skip


def test_what_was_refused_leads_nowhere(asha, me, db) -> None:
    from .service_help import run_capability

    run = run_capability(db, me, "portfolio.health", {"portfolio": "Main"})
    assert "Go on with this" not in asha.get(f"/runs/{run['id']}").text


def test_what_i_own_is_never_chosen_as_the_plan(asha, save, owner) -> None:
    """A preview from Main to Main has no orders and would read as nothing left to do."""
    save("Main")
    page = open_form(asha, "portfolio.preview")
    assert page.now["portfolio"] == "Main" and page.now["plan"] == ""


def test_the_only_plan_is_chosen_as_the_plan(asha, save) -> None:
    held = [{"name": "Main", "plan": False, "text": "Main", "accounts": []},
            {"name": "Next year", "plan": True, "text": "Next year", "accounts": []}]  # fmt: skip
    preview = all_capabilities()["portfolio.preview"]
    start = {f["name"]: f["usual"] for f in forms.fields(preview, {"portfolios": held})}
    assert (start["plan"], start["portfolio"]) == ("Next year", "Main")
